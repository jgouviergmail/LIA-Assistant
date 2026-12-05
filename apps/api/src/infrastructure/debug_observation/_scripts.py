"""Atomic lease and feed transitions. No business key or execution lock is read.

Every related key expires with its lease. Tokens remain inside the lease, never
on either notification channel. The global indices are bounded by admission.
"""

CONTROL = """
local lease, idx, throttle, reservations = KEYS[1], KEYS[2], KEYS[3], KEYS[4]
local member, owner, token, scope, op = ARGV[1], ARGV[2], ARGV[3], ARGV[4], ARGV[5]
local seq, ttl, wake_ms = tonumber(ARGV[6]), tonumber(ARGV[7]), tonumber(ARGV[8])
local t = redis.call('TIME')
local now = tonumber(t[1]) * 1000 + math.floor(tonumber(t[2]) / 1000)
local function announce()
  redis.call('PUBLISH', ARGV[9], member)
end
if op == 'reserve' then
  local existing = redis.call('GET', KEYS[8])
  if existing then return 'existing:' .. existing end
  if redis.call('EXISTS', lease) == 1 then return 'exists' end
  redis.call('ZREMRANGEBYSCORE', reservations, '-inf', now)
  if redis.call('ZCARD', reservations) >= tonumber(ARGV[11]) then return 'capacity' end
  local owned = 0
  for _, other in ipairs(redis.call('ZRANGE', reservations, 0, -1)) do
    if redis.call('HGET', ARGV[12] .. other, 'owner') == owner then owned = owned + 1 end
  end
  if owned >= tonumber(ARGV[13]) then return 'capacity' end
  if tonumber(redis.call('GET', KEYS[9]) or '0') >= tonumber(ARGV[15]) or
     tonumber(redis.call('GET', KEYS[10]) or '0') >= tonumber(ARGV[16]) then return 'rate_limited' end
  for _, key in ipairs({KEYS[9], KEYS[10]}) do
    if redis.call('INCR', key) == 1 then redis.call('PEXPIRE', key, 1000) end
  end
  redis.call('HSET', lease, 'owner', owner, 'token', token, 'scope', scope,
    'phase', 'pending', 'version', 0, 'seq', 0, 'admin', ARGV[14], 'operation', KEYS[8])
  redis.call('PEXPIRE', lease, ttl)
  redis.call('ZADD', reservations, now + ttl, member)
  redis.call('PEXPIRE', reservations, math.max(ttl, redis.call('PTTL', reservations)))
  redis.call('SET', KEYS[8], member, 'PX', ttl * 2)
  return 'reserved'
end
if redis.call('EXISTS', lease) == 0 then return 'missing' end
if redis.call('HGET', lease, 'owner') ~= owner or
   redis.call('HGET', lease, 'token') ~= token or
   redis.call('HGET', lease, 'scope') ~= scope then return 'refused' end
local phase = redis.call('HGET', lease, 'phase')
if op == 'close' then
  if phase == 'closed' then return 'closed' end
  redis.call('HSET', lease, 'phase', 'closed')
  redis.call('HINCRBY', lease, 'version', 1)
  redis.call('ZREM', idx, member)
  redis.call('ZREM', reservations, member)
  redis.call('DEL', KEYS[5], KEYS[6], KEYS[7])
  redis.call('PEXPIRE', lease, ttl)
  announce()
  return 'closed'
end
if phase == 'closed' then return 'closed' end
if op == 'activate' and phase ~= 'pending' then return 'already_attached' end
if op == 'renew' and phase ~= 'active' then return 'refused' end
if seq <= tonumber(redis.call('HGET', lease, 'seq')) then return 'duplicate' end
redis.call('ZREMRANGEBYSCORE', idx, '-inf', now)
local before = redis.call('ZCARD', idx)
redis.call('HSET', lease, 'phase', 'active', 'seq', seq)
redis.call('HINCRBY', lease, 'version', 1)
redis.call('PEXPIRE', lease, ttl)
local operation_key = redis.call('HGET', lease, 'operation')
if operation_key and redis.call('GET', operation_key) == member then
  redis.call('PEXPIRE', operation_key, ttl * 2)
end
redis.call('ZADD', idx, now + ttl, member)
redis.call('PEXPIRE', idx, math.max(ttl, redis.call('PTTL', idx)))
redis.call('ZADD', reservations, now + ttl, member)
redis.call('PEXPIRE', reservations, math.max(ttl, redis.call('PTTL', reservations)))
for _, key in ipairs({KEYS[5], KEYS[6], KEYS[7]}) do
  if redis.call('EXISTS', key) == 1 then redis.call('PEXPIRE', key, ttl) end
end
announce()
local permitted = redis.call('SET', throttle, 'wake', 'NX', 'PX', wake_ms)
if before == 0 or permitted then
  redis.call('PUBLISH', ARGV[10], '{"kind":"observation_wake"}')
end
return 'active'
"""

READ = """
local v = redis.call('HMGET', KEYS[1], 'owner', 'scope', 'phase', 'version', 'admin')
local ttl = redis.call('PTTL', KEYS[1])
if v[3] ~= 'active' or ttl <= 0 then return 'null' end
return cjson.encode({owner=v[1], scope=v[2], version=tonumber(v[4]),
  admin=v[5]=='1', ttl=ttl})
"""

SNAPSHOT = """
local result = {}
for _, member in ipairs(redis.call('ZRANGE', KEYS[1], 0, tonumber(ARGV[2]) - 1)) do
  local key = ARGV[1] .. member
  local v = redis.call('HMGET', key, 'owner', 'scope', 'phase', 'version', 'admin')
  local ttl = redis.call('PTTL', key)
  if v[3] == 'active' and ttl > 0 then
    table.insert(result, cjson.encode({member=member, owner=v[1], scope=v[2],
      version=tonumber(v[4]), admin=v[5]=='1', ttl=ttl}))
  end
end
return result
"""

APPEND_FEED = """
local function append_feed(stream, sizes, body, producer, seq, max_events, max_bytes, ttl)
  local ordinal = redis.call('HINCRBY', sizes, 'published', 1)
  local cursor = redis.call('XADD', stream, '*', 'body', body, 'producer', producer, 'seq', seq, 'ordinal', ordinal)
  local total = redis.call('HINCRBY', sizes, 'bytes', string.len(body))
  while redis.call('XLEN', stream) > max_events or total > max_bytes do
    local head = redis.call('XRANGE', stream, '-', '+', 'COUNT', 1)[1]
    total = redis.call('HINCRBY', sizes, 'bytes', -string.len(head[2][2]))
    redis.call('XDEL', stream, head[1])
  end
  redis.call('PEXPIRE', stream, ttl)
  redis.call('PEXPIRE', sizes, ttl)
  return cursor
end
"""

PUBLISH = APPEND_FEED + """
local lease, stream, watermarks, sizes = KEYS[1], KEYS[2], KEYS[3], KEYS[4]
if redis.call('HGET', lease, 'phase') ~= 'active' or redis.call('PTTL', lease) <= 0 then return 'closed' end
if redis.call('HGET', lease, 'owner') ~= ARGV[1] or redis.call('HGET', lease, 'scope') ~= ARGV[2] then return 'refused' end
local body, producer, seq = ARGV[3], ARGV[4], tonumber(ARGV[5])
if ARGV[10] == '1' and redis.call('HGET', lease, 'admin') ~= '1' then return 'refused' end
local function dropped(reason)
  redis.call('HINCRBY', sizes, 'dropped', 1)
  redis.call('PEXPIRE', sizes, redis.call('PTTL', lease))
  return reason
end
if string.len(body) > tonumber(ARGV[6]) then return dropped('oversize') end
-- Older leases may still hold a bare sequence. A UTC fact already carries
-- everything needed to order retention, independently of delivery order.
local function unpack_mark(mark)
  local divider = string.find(mark, '|', 1, true)
  if not divider then return tonumber(mark), '' end
  return tonumber(string.sub(mark, 1, divider - 1)), string.sub(mark, divider + 1)
end
local prev = redis.call('HGET', watermarks, producer)
local previous_seq, stamp = 0, ''
if prev then previous_seq, stamp = unpack_mark(prev) end
if previous_seq >= seq then return 'duplicate' end
local ok, fact = pcall(cjson.decode, body)
if ok and type(fact) == 'table' and type(fact.observed_at) == 'string' and type(fact.event_id) == 'string' then
  local seconds, fraction = string.match(fact.observed_at, '^(%d%d%d%d%-%d%d%-%d%dT%d%d:%d%d:%d%d)%.?(%d*)Z$')
  if seconds then
    local captured = seconds .. string.sub(fraction .. '000000', 1, 6) .. fact.event_id
    if captured > stamp then stamp = captured end
  end
end
if not prev and redis.call('HLEN', watermarks) >= tonumber(ARGV[9]) then
  local marks = redis.call('HGETALL', watermarks)
  local oldest, oldest_stamp = nil, nil
  for i = 1, #marks, 2 do
    local _, candidate = unpack_mark(marks[i + 1])
    if not oldest_stamp or candidate < oldest_stamp then oldest, oldest_stamp = marks[i], candidate end
  end
  if stamp <= oldest_stamp then return dropped('producer_capacity') end
  redis.call('HDEL', watermarks, oldest)
end
redis.call('HSET', watermarks, producer, ARGV[5] .. '|' .. stamp)
local remaining = redis.call('PTTL', lease)
redis.call('PEXPIRE', watermarks, remaining)
return append_feed(stream, sizes, body, producer, seq, tonumber(ARGV[7]), tonumber(ARGV[8]), remaining)
"""

DROPPED = """
if redis.call('HGET', KEYS[1], 'phase') ~= 'active' then return 0 end
if redis.call('HGET', KEYS[1], 'owner') ~= ARGV[1] or
   redis.call('HGET', KEYS[1], 'scope') ~= ARGV[2] then return 0 end
local ttl = redis.call('PTTL', KEYS[1])
if ttl <= 0 then return 0 end
local count = redis.call('HINCRBY', KEYS[2], 'dropped', ARGV[3])
redis.call('PEXPIRE', KEYS[2], ttl)
return count
"""

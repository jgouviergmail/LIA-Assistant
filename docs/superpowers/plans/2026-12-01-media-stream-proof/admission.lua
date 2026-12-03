-- Laboratory protocol only. One record makes partial key loss a closed admission.
local key = KEYS[1]
local op, epoch, job, owner, call = ARGV[1], ARGV[2], ARGV[3], ARGV[4], ARGV[5]
local clock = redis.call('TIME')
local now = tonumber(clock[1]) + tonumber(clock[2]) / 1000000
local run_id = string.match(redis.call('INFO', 'server'), 'run_id:([^\r\n]+)')
local raw = redis.call('GET', key)
local state = raw and cjson.decode(raw) or nil
local function save(result)
    redis.call('SET', key, cjson.encode(state), 'EX', 86400)
    return cjson.encode(result)
end
if not state or state.run_id ~= run_id then
    state = {epoch=ARGV[6], run_id=run_id, ready=now+11, next_at=now+11,
             jobs={}, calls={}, queue={}}
    return save({status='quarantine', epoch=state.epoch, now=now, ready=state.ready})
end
if state.epoch ~= epoch then
    return cjson.encode({status='lost_epoch', epoch=state.epoch})
end
for id, value in pairs(state.calls) do
    if value.until_at <= now then state.calls[id] = nil end
end
for id, value in pairs(state.jobs) do
    if value.until_at <= now or value.deadline <= now then state.jobs[id] = nil end
end
for index=#state.queue,1,-1 do
    if state.queue[index].expires <= now then table.remove(state.queue, index) end
end
local function count(values)
    local total = 0
    for _ in pairs(values) do total = total + 1 end
    return total
end
if op == 'enqueue' then
    if state.jobs[job] then return save({status='joined'}) end
    for _, value in ipairs(state.queue) do
        if value.key == job then return save({status='joined'}) end
    end
    if #state.queue >= 64 then return save({status='queue_full'}) end
    table.insert(state.queue, {key=job, expires=now+1800})
    return save({status='queued'})
end
if now < state.ready then return save({status='quarantine', ready=state.ready, now=now}) end
if op == 'claim' then
    if count(state.jobs) >= 2 or not state.queue[1] or state.queue[1].key ~= job then
        return save({status='deferred'})
    end
    table.remove(state.queue, 1)
    state.jobs[job] = {owner=owner, until_at=now+15, deadline=now+180}
    return save({status='claimed'})
end
local held = state.jobs[job]
if not held or held.owner ~= owner then return save({status='lost_owner'}) end
if op == 'renew' then
    held.until_at = math.min(now+15, held.deadline)
    return save({status='renewed'})
end
if op == 'acquire' then
    if state.calls[call] then return save({status='duplicate_call'}) end
    local owned = 0
    for _, value in pairs(state.calls) do
        if value.job == job then owned = owned + 1 end
    end
    local share = math.max(1, math.floor(4/count(state.jobs)))
    if count(state.calls) >= 4 or owned >= share or now < state.next_at then
        return save({status='deferred'})
    end
    state.calls[call] = {owner=owner, job=job, until_at=now+11}
    state.next_at = now+0.125
    return save({status='granted', now=now, count=count(state.calls)})
end
if op == 'release' then
    local permit = state.calls[call]
    if not permit or permit.owner ~= owner then return save({status='lost_call'}) end
    state.calls[call] = nil
    return save({status='released'})
end
if op == 'finish' then
    for _, value in pairs(state.calls) do
        if value.job == job then return save({status='calls_not_closed'}) end
    end
    state.jobs[job] = nil
    return save({status='finished'})
end
return save({status='invalid_operation'})

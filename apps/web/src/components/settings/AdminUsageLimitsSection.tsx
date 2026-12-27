'use client';

import { useEffectRequest } from '@/hooks/useEffectRequest';

import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { ArrowDown, ArrowUp, Gauge, Search, Shield, ShieldOff } from '@/lib/icons';
import { toast } from 'sonner';

import { apiClient, ApiError } from '@/lib/api-client';
import { logger } from '@/lib/logger';
import { languageOf } from '@/i18n/settings';
import { formatCompactNumber, formatEuro } from '@/lib/format';
import { Input } from '@/components/ui/input';
import { TableSkeleton } from '@/components/ui/skeleton';
import { Button } from '@/components/ui/button';
import { Pagination } from '@/components/ui/pagination';
import { UsageGauge } from '@/components/usage/UsageGauge';
import { SettingsSection } from '@/components/settings/SettingsSection';
import { AdminUsageLimitsEditModal } from '@/components/settings/AdminUsageLimitsEditModal';
import { AdminInstanceBudgetCard } from '@/components/settings/AdminInstanceBudgetCard';
import type {
  AdminUsageLimitsListResponse,
  AdminUserUsageLimitResponse,
} from '@/types/usage-limits';

const DEFAULT_PAGE_SIZE = 20;

interface AdminUsageLimitsSectionProps {
  lng: string;
}

/** What the model living in an account took of its period; nothing where none lives. */
function OwnModelShare<T extends number | string>({
  spent,
  written,
}: {
  spent: T | null;
  written: (spent: T) => string;
}) {
  const { t } = useTranslation();
  if (spent === null) return null;
  return (
    <p className="mt-1 text-px-10 leading-tight text-muted-foreground tabular-nums">
      {t('usage_limits.table.own_model', { share: written(spent) })}
    </p>
  );
}

/**
 * Admin section for managing per-user usage limits.
 *
 * Displays a searchable, paginated table of all users with their
 * limits configuration and current usage gauges.
 * Supports inline block toggle and modal-based limit editing.
 */
export function AdminUsageLimitsSection({ lng }: AdminUsageLimitsSectionProps) {
  const { t } = useTranslation();
  const euros = (amount: number) => formatEuro(amount, 2, languageOf(lng));

  // State
  const [users, setUsers] = useState<AdminUserUsageLimitResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_PAGE_SIZE);
  const [search, setSearch] = useState('');
  const [sortBy, setSortBy] = useState<'email' | 'is_usage_blocked' | 'created_at'>('created_at');
  const [sortOrder, setSortOrder] = useState<'asc' | 'desc'>('desc');
  const [loading, setLoading] = useState(true);
  const [editUser, setEditUser] = useState<AdminUserUsageLimitResponse | null>(null);
  const [featureDisabled, setFeatureDisabled] = useState(false);

  // Fetch users — a superseded or cleaned-up read aborts its transport too.
  const fetchUsers = useCallback(
    async (signal: AbortSignal) => {
      setLoading(true);
      try {
        const params: Record<string, string | number> = {
          page,
          page_size: pageSize,
          sort_by: sortBy,
          sort_order: sortOrder,
        };
        if (search) params.search = search;

        const response = await apiClient.get<AdminUsageLimitsListResponse>(
          '/usage-limits/admin/users',
          { params, signal }
        );
        if (signal.aborted) return;
        setUsers(response.users);
        setTotal(response.total);
        setTotalPages(response.total_pages);
      } catch (err) {
        if (signal.aborted) return;
        if (err instanceof ApiError && err.status === 404) {
          // Feature disabled (router not registered) — hide section
          setFeatureDisabled(true);
          return;
        }
        logger.error('Failed to fetch usage limits', err as Error, {
          component: 'AdminUsageLimitsSection',
        });
        toast.error(t('usage_limits.error.loading'));
      } finally {
        if (!signal.aborted) setLoading(false);
      }
    },
    [page, pageSize, search, sortBy, sortOrder, t]
  );

  useEffectRequest(fetchUsers);

  // Search debounce
  const [searchInput, setSearchInput] = useState('');
  useEffect(() => {
    const timer = setTimeout(() => {
      setSearch(searchInput);
      setPage(1);
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Sort handler
  const handleSort = (column: typeof sortBy) => {
    if (sortBy === column) {
      setSortOrder(prev => (prev === 'asc' ? 'desc' : 'asc'));
    } else {
      setSortBy(column);
      setSortOrder('asc');
    }
    setPage(1);
  };

  // Block toggle handler with optimistic update and revert on error
  const handleBlockToggle = async (user: AdminUserUsageLimitResponse) => {
    const newBlocked = !user.is_usage_blocked;
    const previousUsers = [...users];

    // Optimistic update
    setUsers(prev =>
      prev.map(u => (u.user_id === user.user_id ? { ...u, is_usage_blocked: newBlocked } : u))
    );

    try {
      const updated = await apiClient.put<AdminUserUsageLimitResponse>(
        `/usage-limits/admin/users/${user.user_id}/block`,
        {
          is_usage_blocked: newBlocked,
          blocked_reason: newBlocked ? t('usage_limits.edit.default_block_reason') : null,
        }
      );
      // Merge server response into local state (no full refetch → no focus loss)
      setUsers(prev => prev.map(u => (u.user_id === updated.user_id ? updated : u)));
    } catch (err) {
      // Revert optimistic update
      setUsers(previousUsers);
      logger.error('Usage limit block toggle failed', err as Error, {
        component: 'AdminUsageLimitsSection',
      });
      toast.error(t('usage_limits.edit.error'));
    }
  };

  // Modal save handler — merge updated user into local state (no full refetch)
  const handleSave = async (updatedUser?: AdminUserUsageLimitResponse) => {
    setEditUser(null);
    if (updatedUser) {
      setUsers(prev => prev.map(u => (u.user_id === updatedUser.user_id ? updatedUser : u)));
    }
    toast.success(t('usage_limits.edit.success'));
  };

  // Helper to build LimitDetail for inline gauges
  const buildDetail = (current: number, limit: number | null) => ({
    current,
    limit,
    usage_pct: limit !== null && limit > 0 ? (current / limit) * 100 : null,
    exceeded: limit !== null && current >= limit,
  });

  // Don't render if feature is disabled (404 from backend)
  if (featureDisabled) return null;

  return (
    <SettingsSection
      value="admin-usage-limits"
      title={t('usage_limits.title')}
      description={t('usage_limits.description')}
      icon={Gauge}
    >
      {/* Instance-wide ceiling: bounds the deployment, where the table below
          bounds one account at a time. */}
      <AdminInstanceBudgetCard lng={lng} />

      {/* Search */}
      <div className="relative mb-4">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" />
        <Input
          aria-label={t('usage_limits.search_placeholder')}
          placeholder={t('usage_limits.search_placeholder')}
          value={searchInput}
          onChange={e => setSearchInput(e.target.value)}
          className="pl-9"
        />
      </div>

      {/* Table */}
      <div className="overflow-x-auto">
        <table className="w-full text-xs">
          <thead>
            <tr className="border-b text-left text-muted-foreground">
              <th
                className="pb-2 pr-3 font-medium w-40 cursor-pointer hover:text-foreground transition-colors select-none"
                onClick={() => handleSort('email')}
              >
                <span className="inline-flex items-center gap-1">
                  {t('usage_limits.table.email')}
                  {sortBy === 'email' &&
                    (sortOrder === 'asc' ? (
                      <ArrowUp className="h-3 w-3" />
                    ) : (
                      <ArrowDown className="h-3 w-3" />
                    ))}
                </span>
              </th>
              <th className="pb-2 pr-3 font-medium">{t('usage_limits.table.tokens')}</th>
              <th className="pb-2 pr-3 font-medium">{t('usage_limits.table.messages')}</th>
              <th className="pb-2 pr-3 font-medium">{t('usage_limits.table.cost')}</th>
              <th
                className="pb-2 pr-2 font-medium w-12 text-center cursor-pointer hover:text-foreground transition-colors select-none"
                onClick={() => handleSort('is_usage_blocked')}
              >
                <span className="inline-flex items-center gap-1 justify-center">
                  {t('usage_limits.table.blocked')}
                  {sortBy === 'is_usage_blocked' &&
                    (sortOrder === 'asc' ? (
                      <ArrowUp className="h-3 w-3" />
                    ) : (
                      <ArrowDown className="h-3 w-3" />
                    ))}
                </span>
              </th>
              <th className="pb-2 font-medium w-20">{t('usage_limits.table.actions')}</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr>
                <td colSpan={6} className="py-4">
                  <TableSkeleton rows={3} label={t('common.loading')} />
                </td>
              </tr>
            ) : users.length === 0 ? (
              <tr>
                <td colSpan={6} className="py-8 text-center text-muted-foreground">
                  {t('usage_limits.table.no_results')}
                </td>
              </tr>
            ) : (
              users.map(user => (
                <tr key={user.user_id} className="border-b border-border hover:bg-muted/30">
                  <td className="py-2 pr-3 w-40">
                    <div className="font-medium truncate max-w-[10rem]" title={user.email}>
                      {user.email}
                    </div>
                    {user.full_name && (
                      <div className="text-muted-foreground truncate max-w-[10rem]">
                        {user.full_name}
                      </div>
                    )}
                  </td>
                  <td className="py-2 pr-3 w-52">
                    {/* Cycle tokens */}
                    {user.token_limit_per_cycle !== null && (
                      <UsageGauge
                        detail={buildDetail(user.cycle_tokens, user.token_limit_per_cycle)}
                        label={t('usage_limits.mode.period')}
                        mode="period"
                        t={t}
                        size="sm"
                      />
                    )}
                    {/* Absolute tokens */}
                    {user.token_limit_absolute !== null && (
                      <div className={user.token_limit_per_cycle !== null ? 'mt-2' : ''}>
                        <UsageGauge
                          detail={buildDetail(user.total_tokens, user.token_limit_absolute)}
                          label={t('usage_limits.mode.absolute')}
                          mode="absolute"
                          t={t}
                          size="sm"
                        />
                      </div>
                    )}
                    {/* Both unlimited */}
                    {user.token_limit_per_cycle === null && user.token_limit_absolute === null && (
                      <span className="text-muted-foreground">{t('usage_limits.unlimited')}</span>
                    )}
                    <OwnModelShare
                      spent={user.own_model_cycle_tokens}
                      written={tokens => formatCompactNumber(tokens, lng)}
                    />
                  </td>
                  <td className="py-2 pr-3 w-52">
                    {user.message_limit_per_cycle !== null && (
                      <UsageGauge
                        detail={buildDetail(user.cycle_messages, user.message_limit_per_cycle)}
                        label={t('usage_limits.mode.period')}
                        mode="period"
                        t={t}
                        size="sm"
                      />
                    )}
                    {user.message_limit_absolute !== null && (
                      <div className={user.message_limit_per_cycle !== null ? 'mt-2' : ''}>
                        <UsageGauge
                          detail={buildDetail(user.total_messages, user.message_limit_absolute)}
                          label={t('usage_limits.mode.absolute')}
                          mode="absolute"
                          t={t}
                          size="sm"
                        />
                      </div>
                    )}
                    {user.message_limit_per_cycle === null &&
                      user.message_limit_absolute === null && (
                        <span className="text-muted-foreground">{t('usage_limits.unlimited')}</span>
                      )}
                  </td>
                  <td className="py-2 pr-3 w-52">
                    {user.cost_limit_per_cycle !== null && (
                      <UsageGauge
                        detail={buildDetail(user.cycle_cost, user.cost_limit_per_cycle)}
                        label={t('usage_limits.mode.period')}
                        mode="period"
                        formatValue={euros}
                        t={t}
                        size="sm"
                      />
                    )}
                    {user.cost_limit_absolute !== null && (
                      <div className={user.cost_limit_per_cycle !== null ? 'mt-2' : ''}>
                        <UsageGauge
                          detail={buildDetail(user.total_cost, user.cost_limit_absolute)}
                          label={t('usage_limits.mode.absolute')}
                          mode="absolute"
                          formatValue={euros}
                          t={t}
                          size="sm"
                        />
                      </div>
                    )}
                    {user.cost_limit_per_cycle === null && user.cost_limit_absolute === null && (
                      <span className="text-muted-foreground">{t('usage_limits.unlimited')}</span>
                    )}
                    <OwnModelShare
                      spent={user.own_model_cycle_cost}
                      written={spent => euros(Number(spent))}
                    />
                  </td>
                  <td className="py-2 pr-3">
                    <button
                      onClick={() => handleBlockToggle(user)}
                      aria-label={
                        user.is_usage_blocked
                          ? t('usage_limits.table.unblock')
                          : t('usage_limits.table.block')
                      }
                      className={`p-1.5 rounded-lg transition-colors ${
                        user.is_usage_blocked
                          ? 'bg-destructive/10 text-destructive hover:bg-destructive/20'
                          : 'bg-muted text-muted-foreground hover:bg-muted/80'
                      }`}
                      title={
                        user.is_usage_blocked
                          ? t('usage_limits.table.unblock')
                          : t('usage_limits.table.block')
                      }
                    >
                      {user.is_usage_blocked ? (
                        <ShieldOff className="h-4 w-4" />
                      ) : (
                        <Shield className="h-4 w-4" />
                      )}
                    </button>
                  </td>
                  <td className="py-2">
                    <Button variant="outline" size="sm" onClick={() => setEditUser(user)}>
                      {t('usage_limits.table.edit')}
                    </Button>
                  </td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      {/* Pagination */}
      <Pagination
        currentPage={page}
        totalPages={totalPages}
        onPageChange={setPage}
        pageSize={pageSize}
        onPageSizeChange={setPageSize}
        totalItems={total}
        loading={loading}
        variant="justified"
        labels={{
          previous: t('common.previous'),
          next: t('common.next'),
          pageInfo: (current, pages) =>
            t('usage_limits.table.page_info', { page: current, totalPages: pages, total }),
          itemsPerPage: t('common.pagination.items_per_page'),
          totalItems: count => t('common.pagination.total_items', { count }),
        }}
        className="mt-4"
      />

      {/* Edit Modal */}
      {editUser && (
        <AdminUsageLimitsEditModal
          user={editUser}
          open={!!editUser}
          onClose={() => setEditUser(null)}
          onSave={handleSave}
        />
      )}
    </SettingsSection>
  );
}

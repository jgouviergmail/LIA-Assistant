'use client';

import type { Ref } from 'react';
import type { TFunction } from 'i18next';

import { FilterChip } from '@/components/ui/filter-chip';
import { ListChoice, ListControls, ListFilters, ListSearch } from '@/components/ui/list-toolbar';
import { ArrowUpDown, Check, CircleOff, type LucideIcon } from '@/lib/icons';
import {
  MCP_SERVER_LIST_SORTS,
  type MCPServerListCriteria,
  type MCPServerListSort,
  type MCPServerStateFilter,
} from '@/lib/mcp-server-list';

const PREFIX = 'settings.mcp.list';

type ServerState = Exclude<MCPServerStateFilter, 'all'>;

/** How many servers each state chip keeps, for the words searched. */
export type MCPServerStateCounts = Readonly<Record<ServerState, number>>;

interface CriteriaProps {
  value: MCPServerListCriteria;
  onChange: (value: MCPServerListCriteria) => void;
  t: TFunction;
}

/**
 * The MCP list's search — the settings lists' own (the knowledge spaces'). On a wide
 * screen it shares its line with the ways to add a server (owner request 2026-12-09).
 */
export function MCPServerListSearch({ value, onChange, t }: CriteriaProps) {
  return (
    <ListSearch
      query={value.q}
      onQuery={q => onChange({ ...value, q })}
      searchLabel={t(`${PREFIX}.search`)}
    />
  );
}

/**
 * The order and the two chips that keep the servers switched on or the ones switched off
 * (pressing one releases the other), on one line (owner request 2026-12-09); each chip says
 * how many servers it keeps, so the list's own count is gone. Folded behind « Filters » on
 * a phone, as every settings list.
 */
export function MCPServerListFilters({
  value,
  onChange,
  counts,
  activeChipRef,
  t,
}: CriteriaProps & {
  counts: MCPServerStateCounts;
  /** The « active » chip: where the focus lands when it emptied the view. */
  activeChipRef?: Ref<HTMLButtonElement>;
}) {
  const chip = (state: ServerState, icon: LucideIcon, ref?: Ref<HTMLButtonElement>) => {
    const label = t(`${PREFIX}.only_${state}`);
    const count = t('common.count_parenthesized', { count: counts[state] });
    return (
      <FilterChip
        ref={ref}
        active={value.state === state}
        label={label}
        icon={icon}
        trail={<span className="tabular-nums text-muted-foreground">{count}</span>}
        name={`${label} ${count}`}
        data-count={counts[state]}
        onToggle={() => onChange({ ...value, state: value.state === state ? 'all' : state })}
      />
    );
  };
  return (
    <ListFilters
      active={value.state === 'all' ? [] : [t(`${PREFIX}.only_${value.state}`)]}
      surface="nested"
    >
      <ListControls>
        <ListChoice<MCPServerListSort>
          icon={ArrowUpDown}
          label={t(`${PREFIX}.sort`)}
          value={value.sort}
          options={MCP_SERVER_LIST_SORTS.map(key => ({
            value: key,
            label: t(`${PREFIX}.sort_${key}`),
          }))}
          onChange={sort => onChange({ ...value, sort })}
        />
        <div className="flex flex-wrap items-center gap-2">
          {chip('active', Check, activeChipRef)}
          {chip('inactive', CircleOff)}
        </div>
      </ListControls>
    </ListFilters>
  );
}

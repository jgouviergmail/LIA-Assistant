/**
 * The zone a person's times are shown in.
 *
 * The account's zone (Settings › Timezone), which the server always sets: its default is the
 * server's own (`DEFAULT_USER_DISPLAY_TIMEZONE`), never restated in the page. Before the
 * account answers, the device's own zone stands in — a passing state, never a zone written in
 * the code.
 */
export function accountTimezone(user: { timezone?: string | null } | null | undefined): string {
  return user?.timezone || new Intl.DateTimeFormat().resolvedOptions().timeZone;
}

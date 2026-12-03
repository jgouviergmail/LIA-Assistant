/**
 * What a News article is filed under: the server's closed vocabulary, in the order a reader
 * is offered it (owner, 2026-12-02).
 *
 * An article may carry several categories; « misc » is what remains when none of the others
 * fits. Advertising is no category: an article judged to be one says so apart
 * (`NewsItem.commercial`). The list is held to the API's own by a test on its side
 * (`test_news_category_frontend_sync.py`): a category the server files and the page cannot
 * name would be an article nobody can find.
 *
 * Pure: no icon, no translation.
 */
export const NEWS_CATEGORIES = [
  'news',
  'international',
  'politics',
  'economy',
  'social',
  'culture',
  'sport',
  'planet',
  'science',
  'opinion',
  'technology',
  'entertainment',
  'health',
  'misc',
] as const;
export type NewsCategory = (typeof NEWS_CATEGORIES)[number];

/**
 * @param value - A string from an address or a stored choice.
 * @returns Whether it names a category.
 */
export function isNewsCategory(value: string): value is NewsCategory {
  return NEWS_CATEGORIES.some(category => category === value);
}

/**
 * @param values - Categories in any order, possibly repeated or unknown.
 * @returns The known ones, once each, in the order a reader is offered them.
 */
export function newsCategoriesOf(values: readonly string[]): NewsCategory[] {
  return NEWS_CATEGORIES.filter(category => values.includes(category));
}

/**
 * The categories a selection shows as chosen. « My categories » with none named reads the
 * favourites: they are the ones chosen, and they are shown as such (owner, 2026-12-02).
 *
 * @param mine - Whether the selection is « my categories ».
 * @param named - The categories the address names.
 * @param favourites - The account's favourite categories.
 * @returns The categories drawn as chosen.
 */
export function chosenNewsCategories(
  mine: boolean,
  named: readonly NewsCategory[],
  favourites: readonly NewsCategory[]
): readonly NewsCategory[] {
  return mine && named.length === 0 ? favourites : named;
}

/**
 * The categories to name once one of those shown is toggled, in the order a reader is
 * offered them. Under « my categories », naming exactly the favourites is naming none: the
 * address stays the view's own, and leaving none chosen comes back to the favourites.
 *
 * @param mine - Whether the selection is « my categories ».
 * @param named - The categories the address names.
 * @param favourites - The account's favourite categories.
 * @param category - The category toggled.
 * @returns The categories the address names next.
 */
export function toggledNewsCategories(
  mine: boolean,
  named: readonly NewsCategory[],
  favourites: readonly NewsCategory[],
  category: NewsCategory
): NewsCategory[] {
  const chosen = chosenNewsCategories(mine, named, favourites);
  const next = NEWS_CATEGORIES.filter(known => chosen.includes(known) !== (known === category));
  const allFavourites =
    mine && next.length === favourites.length && next.every(known => favourites.includes(known));
  return allFavourites ? [] : next;
}

/**
 * @param category - A category.
 * @returns The i18n key of its name.
 */
export function newsCategoryKey(category: NewsCategory): string {
  return `news.categories.${category}`;
}

/**
 * Whether the page offers the categories: the instance judges articles now, and the account
 * did not switch its categories off. What was already filed stays in the records either way.
 *
 * @param limits - The bounds the server publishes, possibly not read yet.
 * @param preferences - The account's choices, possibly not read yet.
 * @returns Whether the category filter, the « my categories » view and the labels are shown.
 */
export function newsCategoriesOffered(
  limits: { labelling?: boolean } | null | undefined,
  preferences: { categories_enabled: boolean } | null | undefined
): boolean {
  return Boolean(limits?.labelling && preferences?.categories_enabled);
}

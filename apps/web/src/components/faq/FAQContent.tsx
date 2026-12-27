'use client';

import { useState, useMemo, useCallback, useId, type ReactNode } from 'react';
import { useTranslation } from '@/i18n/client';
import { type Language } from '@/i18n/settings';
import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from '@/components/ui/accordion';
import { normalizeSearchText } from '@/lib/utils';
import { highlightText, stripHtml } from '@/lib/faq-search';
import { chatDraftHref } from '@/lib/chat-href';
import { openChatDeepLink } from '@/lib/chat-deep-link';
import { FaqAnswer } from './FaqAnswer';
import { Card } from '@/components/ui/card';
import { ChangelogItems } from '@/components/changelog/ChangelogItems';
import { CHANGELOG_VERSION_KEYS, changelogDateKey, changelogTitleKey } from '@/lib/changelog';
import { Button } from '@/components/ui/button';
import { SearchInput } from '@/components/ui/search-input';
import { FAQ_SECTION_ICONS, FAQ_SECTIONS, faqSectionAnchor } from './faq-sections';
import { useFaqSearchDraft } from './faq-search-draft';
import {
  AudioLines,
  Zap,
  HelpCircle,
  Search,
  Network,
  Brain,
  Lock,
  Cpu,
  Languages,
  Activity,
  Volume2,
  Eye,
  ListChecks,
  ChevronDown,
  ChevronUp,
  DollarSign,
  Sparkles,
  Boxes,
  ShieldCheck,
  Compass,
  CalendarClock,
  Plug,
  Smartphone,
  Calculator,
  Stethoscope,
  TabletSmartphone,
  Palette,
  Radio,
  RadioSet,
  HeartPulse,
  Hourglass,
  Globe2,
  Newspaper,
  RefreshCw,
  Layers,
  LayoutGrid,
  LayoutTemplate,
  FolderOpen,
  BadgeCheck,
  Paperclip,
  Blocks,
  Puzzle,
  Library,
  BookOpen,
  Bot,
  Monitor,
  Orbit,
  ImageIcon,
  FileOutput,
  Gamepad2,
  UserCheck,
  Filter,
  MessageCircleHeart,
  History,
  Sunrise,
  PhoneCall,
  Handshake,
  Users,
  Server,
  FileSpreadsheet,
  SlidersHorizontal,
  MapPin,
  Map as MapIcon,
  Gauge,
  ClipboardList,
  ScrollText,
  SquareKanban,
} from '@/lib/icons';

interface FAQContentProps {
  lng: Language;
  /** Callback to show the welcome tutorial. If provided and user has completed onboarding, button is shown. */
  onShowWelcome?: () => void;
  /** Whether to show the "Show welcome" button */
  showWelcomeButton?: boolean;
  /** The door to the user guide, drawn by the server; it leaves while the person searches. */
  guide?: ReactNode;
}

interface FAQQuestion {
  section: string;
  questionKey: string;
  question: string;
  answer: string;
}

const sections = FAQ_SECTIONS;

/**
 * Versions rendered by the changelog accordion, newest first.
 *
 * Re-exported under its historic name: the list itself moved to
 * `lib/changelog.ts` when the landing page started teasing the most recent
 * releases, because two hand-maintained lists would drift apart — and this
 * one has drifted before (six releases shipped invisible for want of a key).
 */
export const changelogVersionKeys = CHANGELOG_VERSION_KEYS;

/**
 * Exported for `__tests__/feature-cards-wiring.test.ts`: a key listed in
 * `featureKeys` without an entry here resolves to `undefined`, and rendering
 * `<undefined />` crashes the whole FAQ page — a failure tsc cannot see through
 * the `as keyof` cast below.
 */
export const featureIcons = {
  world: MapIcon,
  architecture: Network,
  queryAnalyzer: Compass,
  planning: ListChecks,
  semanticTypes: Boxes,
  adaptiveThresholds: Gauge,
  semanticValidation: ShieldCheck,
  memory: Brain,
  interests: Sparkles,
  habits: CalendarClock,
  security: Lock,
  hitl: UserCheck,
  semanticLeakDefense: Filter,
  healthMetrics: Smartphone,
  llm: Cpu,
  i18n: Languages,
  observability: Activity,
  voice: Volume2,
  liveVoice: AudioLines,
  personalRadio: RadioSet,
  expressiveEyes: Eye,
  costTransparency: DollarSign,
  scheduledActions: CalendarClock,
  mcp: Plug,
  mcpApps: Smartphone,
  excalidraw: Palette,
  richResponses: LayoutTemplate,
  multichannel: Radio,
  heartbeatAutonome: HeartPulse,
  anticipatedMoments: Hourglass,
  proactiveDiscussions: MessageCircleHeart,
  webFetch: Globe2,
  geolocation: MapPin,
  knowledgeEnrichment: Newspaper,
  adaptiveReplanner: RefreshCw,
  parallelExecution: Layers,
  dataRegistry: FolderOpen,
  qualityAssurance: BadgeCheck,
  attachments: Paperclip,
  skills: Blocks,
  plugins: Puzzle,
  ragSpaces: Library,
  subAgents: Bot,
  browserControl: Monitor,
  psycheEngine: Brain,
  personalJournals: BookOpen,
  imageGeneration: ImageIcon,
  documentGeneration: FileOutput,
  interactivePages: Gamepad2,
  spaces: LayoutGrid,
  reactMode: Zap,
  proactiveInitiative: Compass,
  todayBriefing: Sunrise,
  telephony: PhoneCall,
  peers: Handshake,
  relations: Users,
  provenance: Search,
  capabilityMap: Orbit,
  selfHosting: Server,
  nativeApps: TabletSmartphone,
  selfDiagnostics: Stethoscope,
  ephemeralScripts: Calculator,
  platformCapabilities: SlidersHorizontal,
  tabularAdmin: FileSpreadsheet,
  meetings: ClipboardList,
  workboard: SquareKanban,
  transparencyRegisters: ScrollText,
};

/**
 * The "How LIA works" cards actually rendered, in display order. A card written
 * and translated into the six locales but absent from this array renders
 * nowhere — see `__tests__/feature-cards-wiring.test.ts`.
 */
export const featureKeys = [
  'world',
  'architecture',
  'queryAnalyzer',
  'planning',
  'semanticTypes',
  'semanticValidation',
  'memory',
  'interests',
  'habits',
  // v1.30.13 (ADR-232): the per-user bounded controller behind journal injection.
  'adaptiveThresholds',
  'security',
  // Three cards shipped complete in the six locales and were never listed here,
  // so they rendered nowhere: `hitl` (rewritten at v1.25.7 for a surface nobody
  // could see), `semanticLeakDefense` (v1.20.6) and `healthMetrics` (v1.17.1).
  // Same never-wired class as the FAQ sections repaired on 2026-07-13.
  'hitl',
  'semanticLeakDefense',
  'healthMetrics',
  'llm',
  'i18n',
  'observability',
  'voice',
  // Wired at v1.47.0 with ADR-299/300 — the real-time Live mode on the person's own key.
  'liveVoice',
  'personalRadio',
  // v1.30.16 (ADR-240): the signal-driven companion widget on the chat page.
  'expressiveEyes',
  'costTransparency',
  'scheduledActions',
  'mcp',
  'mcpApps',
  'excalidraw',
  'multichannel',
  'heartbeatAutonome',
  // v1.44.2, ADR-281: the heartbeat is periodic, a moment is an instant.
  'anticipatedMoments',
  // v3.4.0, ADR-358/359/360: a notification tells, a discussion invites a reply.
  'proactiveDiscussions',
  'webFetch',
  // Wired at v1.30.0 alongside ADR-219: the card existed in the six locales
  // since the dual-source days and was part of the pre-featureKeys curation;
  // the generalized cascade made it a differentiator worth showing.
  'geolocation',
  'knowledgeEnrichment',
  'adaptiveReplanner',
  'parallelExecution',
  'dataRegistry',
  'qualityAssurance',
  'attachments',
  'skills',
  // Wired at v1.30.7 with ADR-225 — the Agent Plugins open-standard client.
  'plugins',
  'ragSpaces',
  'subAgents',
  'browserControl',
  'psycheEngine',
  'personalJournals',
  'imageGeneration',
  'documentGeneration',
  'interactivePages',
  // v6.0.0 (ADR-392, ADR-396, ADR-398, ADR-401): Writing, Media and the private practice spaces.
  'spaces',
  'reactMode',
  'proactiveInitiative',
  'todayBriefing',
  'telephony',
  'peers',
  'relations',
  'richResponses',
  'provenance',
  'capabilityMap',
  'selfHosting',
  'nativeApps',
  'selfDiagnostics',
  'ephemeralScripts',
  // Wired at v1.39.0 with ADR-258 — meeting recording and structured minutes.
  'meetings',
  // Wired at v1.44.0 with ADR-276 — the workboard.
  'workboard',
  // Wired at v1.41.0 with ADR-263 — the two transparency registers.
  'transparencyRegisters',
  'platformCapabilities',
  'tabularAdmin',
];

/**
 * The FAQ's search field: it keeps what is typed, so that a keystroke draws it and not the FAQ
 * (`useFaqSearchDraft`); the FAQ is searched on Enter.
 */
function FAQSearchField({
  label,
  clearLabel,
  onSearch,
}: {
  label: string;
  clearLabel: string;
  onSearch: (query: string) => void;
}) {
  const { draft, change, submit } = useFaqSearchDraft(onSearch);
  return (
    <form role="search" aria-label={label} className="min-w-0 flex-1" onSubmit={submit}>
      <SearchInput
        value={draft}
        onSearchChange={change}
        debounceMs={0}
        enterKeyHint="search"
        placeholder={label}
        clearLabel={clearLabel}
      />
    </form>
  );
}

export function FAQContent({
  lng,
  onShowWelcome,
  showWelcomeButton = false,
  guide,
}: FAQContentProps) {
  const { t } = useTranslation(lng);
  // What was searched; what is typed is the field's own (owner, 2026-12-05: the whole FAQ drawn
  // at every keystroke made the typing lag).
  const [searchQuery, setSearchQuery] = useState('');
  const [showIntro, setShowIntro] = useState(false);
  const [showChangelog, setShowChangelog] = useState(false);
  const introId = useId();
  const changelogId = useId();
  const [browseOpen, setBrowseOpen] = useState<Record<string, string[]>>({});

  // W1: a written example becomes a real intent. The phrase is handed to the
  // chat composer through the shared `?draft=` rail — prefilled, NEVER sent, so
  // the user reads it, edits it and decides.
  const handleExampleClick = useCallback(
    (example: string) => {
      openChatDeepLink(chatDraftHref(lng, example));
    },
    [lng]
  );

  // Build searchable FAQ data
  const faqData = useMemo(() => {
    const data: FAQQuestion[] = [];
    sections.forEach(section => {
      const questionCount = parseInt(t(`faq.sections.${section}.count`));
      for (let i = 1; i <= questionCount; i++) {
        data.push({
          section,
          questionKey: `q${i}`,
          question: t(`faq.sections.${section}.questions.q${i}.question`),
          answer: t(`faq.sections.${section}.questions.q${i}.answer`),
        });
      }
    });
    return data;
  }, [t]);

  // Filter FAQ based on search query (case-insensitive and accent-insensitive)
  const filteredData = useMemo(() => {
    if (!searchQuery.trim()) return null;

    const normalizedQuery = normalizeSearchText(searchQuery.trim());
    return faqData.filter(item => {
      const questionMatch = normalizeSearchText(item.question).includes(normalizedQuery);
      const answerMatch = normalizeSearchText(stripHtml(item.answer)).includes(normalizedQuery);
      return questionMatch || answerMatch;
    });
  }, [faqData, searchQuery]);

  const isSearching = searchQuery.trim().length > 0;
  const resultsCount = filteredData?.length ?? 0;

  // Get sections that have matching questions
  const matchingSections = useMemo(() => {
    if (!filteredData) return new Set<string>();
    return new Set(filteredData.map(item => item.section));
  }, [filteredData]);

  // Get matching question keys by section
  const matchingQuestionsBySection = useMemo(() => {
    if (!filteredData) return new Map<string, Set<string>>();
    const map = new Map<string, Set<string>>();
    filteredData.forEach(item => {
      if (!map.has(item.section)) {
        map.set(item.section, new Set());
      }
      map.get(item.section)!.add(item.questionKey);
    });
    return map;
  }, [filteredData]);

  return (
    <div className="space-y-6">
      {/* Search Bar with optional Welcome Button */}
      <Card className="p-4">
        <div
          className={`flex gap-3 ${showWelcomeButton && onShowWelcome ? 'flex-col sm:flex-row' : ''}`}
        >
          {/* Show Welcome Button - only if user has dismissed onboarding */}
          {showWelcomeButton && onShowWelcome && (
            <Button variant="outline" onClick={onShowWelcome} className="h-10 shrink-0 gap-2">
              <Sparkles className="h-4 w-4" />
              <span>{t('faq.show_welcome')}</span>
            </Button>
          )}

          {/* Searched on Enter (the search key of a phone's keyboard); an emptied field — its ×,
              Escape, its last letter erased — leaves the search at once. */}
          <FAQSearchField
            label={t('faq.search.placeholder')}
            clearLabel={t('faq.search.clear')}
            onSearch={setSearchQuery}
          />
        </div>
        {isSearching && (
          <p role="status" aria-live="polite" className="mt-2 text-sm text-muted-foreground">
            {resultsCount > 0
              ? t('faq.search.results_count', { count: resultsCount })
              : t('faq.search.no_results', { query: searchQuery })}
          </p>
        )}
      </Card>

      {/* Changelog Section - Collapsible */}
      {!isSearching && (
        <Card className="overflow-hidden">
          <button
            onClick={() => setShowChangelog(!showChangelog)}
            aria-expanded={showChangelog}
            aria-controls={changelogId}
            className="w-full p-6 flex items-center justify-between hover:bg-muted/50 transition-colors"
          >
            <div className="flex items-center gap-3">
              <div className="rounded-lg bg-gradient-to-br from-primary/20 to-primary/10 p-2">
                <History className="h-5 w-5 text-primary" />
              </div>
              <div className="text-left">
                <h2 className="text-xl font-semibold">{t('faq.changelog.title')}</h2>
                <p className="text-sm text-muted-foreground">{t('faq.changelog.description')}</p>
              </div>
            </div>
            {showChangelog ? (
              <ChevronUp className="h-5 w-5 text-muted-foreground" />
            ) : (
              <ChevronDown className="h-5 w-5 text-muted-foreground" />
            )}
          </button>

          <div id={changelogId} hidden={!showChangelog}>
            {showChangelog && (
              <div className="px-6 pb-6 pt-2 border-t">
                <Accordion type="multiple" className="w-full">
                  {changelogVersionKeys.map(versionKey => (
                    <AccordionItem key={versionKey} value={`changelog-${versionKey}`}>
                      <AccordionTrigger className="text-left">
                        <div className="flex items-center gap-3">
                          <span className="font-semibold">{t(changelogTitleKey(versionKey))}</span>
                          <span className="text-xs text-muted-foreground font-normal">
                            {t(changelogDateKey(versionKey))}
                          </span>
                        </div>
                      </AccordionTrigger>
                      <AccordionContent>
                        <ChangelogItems version={versionKey} t={t} className="max-w-reading" />
                      </AccordionContent>
                    </AccordionItem>
                  ))}
                </Accordion>
              </div>
            )}
          </div>
        </Card>
      )}

      {/* How it Works Section - Collapsible, then the door to the user guide */}
      {!isSearching && (
        <>
          <Card className="overflow-hidden">
            <button
              onClick={() => setShowIntro(!showIntro)}
              aria-expanded={showIntro}
              aria-controls={introId}
              className="w-full p-6 flex items-center justify-between hover:bg-muted/50 transition-colors"
            >
              <div className="flex items-center gap-3">
                <div className="rounded-lg bg-gradient-to-br from-primary/20 to-primary/10 p-2">
                  <Cpu className="h-5 w-5 text-primary" />
                </div>
                <div className="text-left">
                  <h2 className="text-xl font-semibold">{t('faq.intro.title')}</h2>
                  <p className="text-sm text-muted-foreground">{t('faq.intro.description')}</p>
                </div>
              </div>
              {showIntro ? (
                <ChevronUp className="h-5 w-5 text-muted-foreground" />
              ) : (
                <ChevronDown className="h-5 w-5 text-muted-foreground" />
              )}
            </button>

            <div id={introId} hidden={!showIntro}>
              {showIntro && (
                <div className="px-6 pb-6 pt-2 border-t">
                  <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
                    {featureKeys.map(featureKey => {
                      const Icon = featureIcons[featureKey as keyof typeof featureIcons];
                      return (
                        <div
                          key={featureKey}
                          className="flex gap-3 p-4 rounded-lg bg-muted/30 hover:bg-muted/50 transition-colors"
                        >
                          <div className="rounded-md bg-primary/10 p-2 h-fit">
                            <Icon className="h-4 w-4 text-primary" />
                          </div>
                          <div className="flex-1 min-w-0">
                            <h3 className="font-medium text-sm mb-1">
                              {t(`faq.intro.features.${featureKey}.title`)}
                            </h3>
                            {/* Same rendering contract as the section answers and
                            changelog items below: authored HTML compiled from
                            the repo locales (the charter's app-controlled
                            exemption). 14 of the cards carry <b>/<i> markup
                            that used to display as literal tags. */}
                            <p
                              className="text-xs text-muted-foreground leading-relaxed"
                              dangerouslySetInnerHTML={{
                                __html: t(`faq.intro.features.${featureKey}.description`),
                              }}
                            />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          </Card>
          {guide}
        </>
      )}

      {/* No Results Message */}
      {isSearching && resultsCount === 0 && (
        <Card className="p-8 text-center">
          <Search className="h-12 w-12 mx-auto text-muted-foreground mb-4" />
          <p className="text-lg font-medium text-muted-foreground">
            {t('faq.search.no_results', { query: searchQuery })}
          </p>
          <p className="text-sm text-muted-foreground mt-1">{t('faq.search.no_results_hint')}</p>
        </Card>
      )}

      {/* FAQ Sections */}
      {sections.map(section => {
        const Icon = FAQ_SECTION_ICONS[section];
        const questionCount = parseInt(t(`faq.sections.${section}.count`));

        // If searching, only show sections with matches
        if (isSearching && !matchingSections.has(section)) {
          return null;
        }

        const matchingKeys = matchingQuestionsBySection.get(section);

        return (
          <Card
            key={section}
            id={faqSectionAnchor(section)}
            className="scroll-mt-[calc(6rem+var(--dashboard-bars-h,0px))] p-6"
          >
            <div className="mb-4 flex items-center gap-3">
              <div className="rounded-lg bg-primary/10 p-2">
                <Icon className="h-5 w-5 text-primary" />
              </div>
              <div>
                <h2 className="text-xl font-semibold">{t(`faq.sections.${section}.title`)}</h2>
                <p className="text-sm text-muted-foreground">
                  {t(`faq.sections.${section}.description`)}
                </p>
              </div>
            </div>

            <Accordion
              type="multiple"
              className="w-full"
              value={
                isSearching && matchingKeys
                  ? Array.from(matchingKeys).map(k => `${section}-${k}`)
                  : (browseOpen[section] ?? [])
              }
              onValueChange={value => {
                if (!isSearching) setBrowseOpen(previous => ({ ...previous, [section]: value }));
              }}
            >
              {Array.from({ length: questionCount }, (_, i) => i + 1).map(num => {
                const questionKey = `q${num}`;

                // If searching, only show matching questions
                if (isSearching && matchingKeys && !matchingKeys.has(questionKey)) {
                  return null;
                }

                const question = t(`faq.sections.${section}.questions.${questionKey}.question`);
                const answer = t(`faq.sections.${section}.questions.${questionKey}.answer`);

                return (
                  <AccordionItem key={num} value={`${section}-${questionKey}`}>
                    <AccordionTrigger className="text-left">
                      {isSearching ? (
                        <span
                          dangerouslySetInnerHTML={{
                            __html: highlightText(question, searchQuery),
                          }}
                        />
                      ) : (
                        question
                      )}
                    </AccordionTrigger>
                    <AccordionContent className="text-muted-foreground">
                      <FaqAnswer
                        lng={lng}
                        html={isSearching ? highlightText(answer, searchQuery) : answer}
                        onExampleClick={handleExampleClick}
                      />
                    </AccordionContent>
                  </AccordionItem>
                );
              })}
            </Accordion>
          </Card>
        );
      })}

      {/* Contact Support Section - Always visible */}
      {!isSearching && (
        <Card className="bg-card bg-gradient-to-br from-primary/5 to-primary/5 border-primary/20 p-6">
          <div className="flex items-start gap-4">
            <div className="rounded-lg bg-primary/10 p-3">
              <HelpCircle className="h-6 w-6 text-primary" />
            </div>
            <div className="flex-1">
              <h3 className="text-lg font-semibold mb-2">{t('faq.contact.title')}</h3>
              <p className="text-muted-foreground mb-4">{t('faq.contact.description')}</p>
              <p className="text-sm text-muted-foreground">{t('faq.contact.info')}</p>
            </div>
          </div>
        </Card>
      )}
    </div>
  );
}

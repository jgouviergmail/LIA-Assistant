/** Fictional, populated Tools journeys using the application's actual wire contracts. */
import type {
  CalendarEvent,
  CalendarEventDetail,
  GlobalSearch,
  MailMessage,
  MailSummary,
  WorkbenchAvailability,
  WorkbenchContact,
  WorkbenchDriveItem,
  WorkbenchFileDetail,
  WorkbenchLights,
} from '../../src/lib/workbench/types';
import type { MailSummaryAnswer } from '../../src/lib/workbench/assist';

export const WORKFLOW_NAMES = [
  'tools',
  'tools-search',
  'tools-mail-ask',
  'tools-mail-assist',
  'tools-calendar',
  'tools-tasks',
  'tools-contacts',
  'tools-files',
  'tools-lights',
  'dashboard-actions',
] as const;

const availability: WorkbenchAvailability = {
  tools: [
    {
      tool: 'mail',
      state: 'ready',
      provider: 'google_gmail',
      features: [
        'mark_read',
        'drafts',
        'attachments',
        'attachment_filter',
        'labels',
        'vacation',
        'vacation_subject',
        'vacation_open_end',
        'filters',
        'filter_words',
      ],
      bounds: {
        search_max_chars: 500,
        assist_text_max_chars: 8000,
        assist_instruction_max_chars: 500,
        recipient_query_min_chars: 2,
        recipients_max: 100,
        recipient_max_chars: 320,
        subject_max_chars: 998,
        body_max_chars: 100000,
        attachments_max: 10,
        attachments_max_bytes: 26214400,
        counts_folders_max: 40,
      },
    },
    {
      tool: 'calendar',
      state: 'ready',
      provider: 'google_calendar',
      features: [
        'all_day',
        'conference',
        'notify_attendees',
        'occurrence_edit',
        'event_move',
        'calendar_management',
      ],
      bounds: {
        summary_max_chars: 1024,
        series_max_count: 730,
        location_max_chars: 1024,
        description_max_chars: 8192,
        attendees_max: 100,
        recipient_query_min_chars: 2,
      },
    },
    {
      tool: 'tasks',
      state: 'ready',
      provider: 'google_tasks',
      features: ['list_management', 'subtasks', 'due_date_only', 'task_order'],
      bounds: { title_max_chars: 1024, notes_max_chars: 8192 },
    },
    {
      tool: 'contacts',
      state: 'ready',
      provider: 'google_contacts',
      features: ['multi_valued', 'contact_groups', 'export'],
      bounds: { name_max_chars: 1024, notes_max_chars: 8192 },
    },
    {
      tool: 'files',
      state: 'ready',
      provider: 'google_drive',
      features: ['file_views'],
      bounds: { name_max_chars: 255, text_max_chars: 100000 },
    },
    { tool: 'lights', state: 'ready', provider: 'philips_hue', features: ['scenes'], bounds: {} },
  ],
  limits: {
    page_size: 25,
    bulk_max_items: 50,
    download_max_bytes: 26214400,
    upload_max_bytes: 26214400,
    calendar_window_max_events: 500,
    send_undo_seconds: 10,
    draft_autosave_seconds: 0,
    search_max_chars: 500,
    assist_text_max_chars: 8000,
    assist_instruction_max_chars: 500,
  },
};

export const MAIL_SUBJECT = 'Atlas launch — decisions for Monday';
const mails: MailSummary[] = [
  [
    'Morgan Demo',
    'morgan',
    MAIL_SUBJECT,
    'The prototype is approved. Three decisions remain before launch.',
  ],
  [
    'Sam Demo',
    'sam',
    'Design review — annotated prototype',
    'The accessible navigation and card layouts are ready for review.',
  ],
  [
    'Studio North',
    'studio',
    'Supplier delivery — updated schedule',
    'We can confirm delivery on 22 October, subject to your approval.',
  ],
  [
    'Alex Demo',
    'alex',
    'Friday review — minutes and next steps',
    'Decisions, owners and the updated project checklist.',
  ],
  [
    'City Gallery',
    'gallery',
    'Your photography workshop on Saturday',
    'Your place is reserved for the morning session at 10:00.',
  ],
  [
    'Morgan Demo',
    'morgan',
    'Re: Atlas launch — decisions for Monday',
    'Thanks for the review. I have attached the revised launch budget.',
  ],
  [
    'Sam Demo',
    'sam',
    'Weekend walk — meeting at Bellecour',
    'Shall we meet at 09:30 and walk along the river?',
  ],
  [
    'Demo Library',
    'library',
    'Your reading list for October',
    'Three new titles on design, photography and urban nature.',
  ],
].map(([name, address, subject, snippet], index) => ({
  id: `capture-mail-${index}`,
  thread_id: index === 5 ? 'capture-mail-0' : `capture-mail-${index}`,
  sender: { name, address: `${address}@example.test` },
  subject,
  snippet,
  received_at: `2026-10-${index < 4 ? '12' : '11'}T${String(index < 4 ? 7 - index : 17 - index).padStart(2, '0')}:10:00Z`,
  is_read: index > 2,
  is_starred: index === 0 || index === 4,
  has_attachments: index === 0 || index === 1,
  label_ids: [index < 4 || index === 5 ? 'atlas' : 'personal'],
}));

const message: MailMessage = {
  ...mails[0],
  is_read: true,
  reply_to: [],
  to: [{ name: 'Alex Demo', address: 'alex@example.test' }],
  cc: [{ name: 'Sam Demo', address: 'sam@example.test' }],
  body: 'Hi Alex,\n\nThe prototype passed Friday’s design review. Before the 10:00 meeting, could we settle these three points?\n\n1. Delivery — the project brief targets 19 October, while Studio North proposes 22 October.\n2. Budget — the revised estimate is €4,800, including the photography workshop.\n3. Accessibility — Sam has completed the keyboard and mobile checks.\n\nPlease confirm the delivery date with the supplier and review the attached launch checklist. I will update the team after our meeting.\n\nThanks,\nMorgan',
  attachments: [
    {
      id: 'capture-attachment-1',
      filename: 'Atlas launch checklist.pdf',
      mime_type: 'application/pdf',
      size: 186368,
      previewable: true,
    },
    {
      id: 'capture-attachment-2',
      filename: 'Launch budget.xlsx',
      mime_type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
      size: 65536,
      previewable: true,
    },
  ],
};

const summary: MailSummaryAnswer = {
  gist: 'The Atlas prototype is approved. The delivery date and revised budget need your decision before the team review.',
  key_points: [
    'The project brief says 19 October; the supplier proposes 22 October.',
    'The revised launch estimate is €4,800.',
    'Keyboard and mobile accessibility checks are complete.',
  ],
  actions: [
    'Confirm the delivery date with Studio North.',
    'Review the attached launch checklist before 10:00.',
  ],
  usage: {
    model_name: 'gpt-4.1-mini',
    tokens_in: 680,
    tokens_out: 124,
    tokens_cache: 320,
    cost_eur: 0.00042,
  },
};

const calendars = [
  {
    id: 'primary',
    name: 'Alex · Personal',
    color: '#7c3aed',
    primary: true,
    writable: true,
    manageable: false,
  },
  {
    id: 'atlas',
    name: 'Project Atlas',
    color: '#059669',
    primary: false,
    writable: true,
    manageable: true,
  },
];
const events: CalendarEvent[] = [
  ['12', '08', '09', 'Design review', 'atlas'],
  ['12', '12', '13', 'Project check-in', 'atlas'],
  ['13', '09', '10', 'Supplier delivery call', 'atlas'],
  ['13', '14', '15', 'Photography exhibition', 'primary'],
  ['14', '08', '10', 'Prototype workshop', 'atlas'],
  ['14', '12', '13', 'Lunch with Sam', 'primary'],
  ['15', '09', '10', 'Launch budget review', 'atlas'],
  ['15', '14', '15', 'Team retrospective', 'atlas'],
  ['16', '08', '09', 'Accessibility review', 'atlas'],
  ['16', '13', '14', 'Weekly planning', 'primary'],
  ['17', '08', '10', 'Photography workshop', 'primary'],
].map(([day, start, end, title, calendar], index) => ({
  id: `capture-event-${index}`,
  calendar_id: calendar,
  summary: title,
  all_day: false,
  start: `2026-10-${day}T${start}:${index === 1 ? '30' : '00'}:00Z`,
  end: `2026-10-${day}T${end}:00:00Z`,
  location: calendar === 'atlas' ? 'Demo Studio' : 'Lyon',
  recurring: index === 9,
  conference_url: index === 2 ? 'https://example.test/meet/atlas' : null,
}));
// The rest of the person's week, after the eleven the other captures name by their index:
// evenings, a weekend and the personal calendar, on the person's clock (UTC+2 in October).
const evenings: [string, string, string, string, string][] = [
  ['11', '07:00', '08:00', 'Run along the Rhône', 'Quai Victor Augagneur'],
  ['11', '10:00', '12:00', 'Family brunch', 'Croix-Rousse'],
  ['12', '16:30', '18:00', 'Photography club', 'City Gallery'],
  ['13', '17:30', '19:30', 'Dinner with Camille', 'Vieux Lyon'],
  ['14', '16:00', '17:00', 'Yoga class', 'Studio Bellecour'],
  ['15', '18:00', '20:30', 'Concert at the Auditorium', 'Auditorium de Lyon'],
  ['16', '16:00', '18:00', 'Drinks with the team', 'Demo Studio'],
  ['17', '13:00', '15:00', 'Market with Maya', 'Quai Saint-Antoine'],
];
events.push(
  ...evenings.map(([day, start, end, title, location], index) => ({
    id: `capture-evening-${index}`,
    calendar_id: 'primary',
    summary: title,
    all_day: false,
    start: `2026-10-${day}T${start}:00Z`,
    end: `2026-10-${day}T${end}:00Z`,
    location,
    recurring: title === 'Yoga class' || title === 'Photography club',
    conference_url: null,
  }))
);

/** What one search across the tools finds for « Atlas delivery ». */
const toolsSearch: GlobalSearch = {
  results: [
    {
      tool: 'mail',
      hits: [
        ['capture-mail-2', 'Supplier delivery — updated schedule', 'Studio North · today, 07:10'],
        ['capture-mail-0', 'Atlas launch — decisions for Monday', 'Morgan Demo · today, 09:10'],
        ['capture-mail-5', 'Re: Atlas launch — decisions for Monday', 'Morgan Demo · yesterday'],
      ].map(([id, title, subtitle]) => ({
        id,
        title,
        subtitle,
        mail_folder: 'INBOX',
        calendar_id: null,
        day: null,
        is_folder: false,
      })),
      truncated: false,
      inbox_only: false,
    },
    {
      tool: 'calendar',
      hits: [
        ['capture-event-2', 'Supplier delivery call', '11:00 · Demo Studio', '2026-10-13'],
        ['capture-event-0', 'Design review', '10:00 · Demo Studio, meeting room A', '2026-10-12'],
      ].map(([id, title, subtitle, day]) => ({
        id,
        title,
        subtitle,
        mail_folder: null,
        calendar_id: 'atlas',
        day,
        is_folder: false,
      })),
      truncated: false,
      inbox_only: false,
    },
    {
      tool: 'contacts',
      hits: [
        {
          id: 'people/capture-7',
          title: 'Noa Demo',
          subtitle: 'Delivery manager · Studio North',
          mail_folder: null,
          calendar_id: null,
          day: null,
          is_folder: false,
        },
      ],
      truncated: false,
      inbox_only: false,
    },
    {
      tool: 'files',
      hits: [
        ['capture-file-6', 'Supplier proposal.pdf', 'My Drive › Project Atlas'],
        ['capture-file-2', 'Launch checklist.pdf', 'My Drive › Project Atlas'],
      ].map(([id, title, subtitle]) => ({
        id,
        title,
        subtitle,
        mail_folder: null,
        calendar_id: null,
        day: null,
        is_folder: false,
      })),
      truncated: false,
      inbox_only: false,
    },
  ],
  failed: [],
};

/** The appointment the calendar capture opens: the design review, whole. */
const designReview: CalendarEventDetail = {
  ...events[0],
  location: 'Demo Studio — meeting room A',
  description:
    'Review the annotated prototype, collect feedback and agree on the next design iteration. Bring the accessibility checklist.',
  attendees: [
    { email: 'alex@example.test', name: 'Alex Demo', response: 'accepted' },
    { email: 'morgan@example.test', name: 'Morgan Demo', response: 'accepted' },
    { email: 'sam@example.test', name: 'Sam Demo', response: 'tentative' },
  ],
  organizer: 'morgan@example.test',
  link: 'https://example.test/calendar/design-review',
  reminder_minutes: 15,
  busy: true,
  private: false,
  zone: 'Europe/Paris',
  my_response: 'accepted',
};

const tasks = [
  'Confirm the supplier delivery date',
  'Review the launch budget',
  'Send the annotated prototype',
  'Prepare the accessibility checklist',
  'Book the team review room',
  'Collect feedback from Sam',
  'Update the project brief',
  'Share the final launch checklist',
  'Draft the launch announcement',
  'Order the printed quick-start guides',
  'Confirm the photography workshop booking',
  'Prepare the retrospective agenda',
].map((title, index) => ({
  id: `capture-task-${index}`,
  title,
  notes:
    index === 0
      ? 'Compare the supplier proposal with the date in the project brief, then answer Studio North before 17:00.'
      : index === 8
        ? 'Two short paragraphs for the newsletter and the website.'
        : null,
  completed: index === 6,
  due: `2026-10-${12 + Math.floor(index / 3)}`,
  parent: null,
  position: String(index),
  steps:
    index === 0
      ? [
          { id: 'capture-step-0', title: 'Read Studio North’s new schedule', checked: true },
          { id: 'capture-step-1', title: 'Compare it with the brief', checked: true },
          { id: 'capture-step-2', title: 'Decide in the design review', checked: false },
          { id: 'capture-step-3', title: 'Answer Studio North', checked: false },
        ]
      : [],
  importance: (index === 0 ? 'high' : index === 1 || index === 3 ? 'normal' : null) as
    | 'high'
    | 'normal'
    | null,
  reminder: index === 0 ? '2026-10-12T14:30:00Z' : null,
  repeat: index === 11 ? ('weekly' as const) : null,
}));

/**
 * The address book: fourteen fictional people. Phone numbers are in the ranges ARCEP reserves
 * for fiction (01 99 00 and 06 39 98), so none can reach anyone.
 */
const PEOPLE: [string, string | null, string | null, string][] = [
  // given name, organisation, job title, group
  ['Morgan', 'Project Atlas', 'Project coordinator', 'atlas'],
  ['Sam', 'Project Atlas', 'Interface designer', 'atlas'],
  ['Camille', 'Project Atlas', 'Accessibility lead', 'atlas'],
  ['Theo', 'Project Atlas', 'Developer', 'atlas'],
  ['Ines', 'Photography club', null, 'photo'],
  ['Jamie', 'Photography club', null, 'photo'],
  ['Robin', 'Photography club', 'Club secretary', 'photo'],
  ['Noa', 'Studio North', 'Delivery manager', 'atlas'],
  ['Lou', 'City Gallery', 'Workshop host', 'photo'],
  ['Elliot', 'Demo Library', 'Librarian', 'personal'],
  ['Maya', null, null, 'family'],
  ['Jules', null, null, 'family'],
  ['Nora', 'Lemaire dental practice', 'Receptionist', 'personal'],
  ['Hugo', null, null, 'family'],
];

const contacts: WorkbenchContact[] = PEOPLE.map(([name, organization, job, group], index) => ({
  id: `people/capture-${index}`,
  name: `${name} Demo`,
  given_name: name,
  family_name: 'Demo',
  email: `${name.toLowerCase()}@example.test`,
  phone: `+33 6 39 98 ${String(10 + index).padStart(2, '0')} ${String(40 + index * 3).padStart(2, '0')}`,
  organization,
  name_key: `${name.toLowerCase()} demo`,
  emails: [
    { value: `${name.toLowerCase()}@example.test`, type: group === 'family' ? 'home' : 'work' },
  ],
  phones: [
    {
      value: `+33 6 39 98 ${String(10 + index).padStart(2, '0')} ${String(40 + index * 3).padStart(2, '0')}`,
      type: 'mobile',
    },
  ],
  addresses: [],
  notes: null,
  job_title: job,
  website: null,
  birthday: null,
}));
// The card the capture opens: Morgan, whole.
contacts[0] = {
  ...contacts[0],
  phones: [
    { value: '+33 6 39 98 12 40', type: 'mobile' },
    { value: '+33 1 99 00 34 12', type: 'work' },
  ],
  emails: [
    { value: 'morgan@example.test', type: 'work' },
    { value: 'morgan.home@example.test', type: 'home' },
  ],
  addresses: [{ formatted: '4 quai Saint-Antoine, 69002 Lyon', type: 'work' }],
  notes: 'Coordinates Project Atlas. Prefers a short written recap before each review.',
  website: 'https://example.test/morgan',
  birthday: '--06-14',
};
/** The groups the address book holds, by the people of each. */
const GROUP_COUNTS = PEOPLE.reduce<Record<string, number>>((counts, [, , , group]) => {
  counts[group] = (counts[group] ?? 0) + 1;
  return counts;
}, {});

const files: WorkbenchDriveItem[] = [
  'Project Atlas',
  'Photography',
  'Launch checklist.pdf',
  'Launch budget.xlsx',
  'Design review.docx',
  'Meeting notes.md',
  'Supplier proposal.pdf',
  'Accessibility report.pdf',
].map((name, index) => ({
  id: `capture-file-${index}`,
  name,
  kind: index < 2 ? 'folder' : 'file',
  mime_type:
    index < 2
      ? 'application/vnd.google-apps.folder'
      : name.endsWith('.md')
        ? 'text/markdown'
        : name.endsWith('.xlsx')
          ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
          : name.endsWith('.docx')
            ? 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
            : 'application/pdf',
  modified_at: '2026-10-12T07:10:00Z',
  size: index < 2 ? null : 42000 * index,
  web_url: null,
  target_id: null,
  target_kind: null,
  formats: [],
  downloadable: index >= 2,
  starred: index === 2,
  previewable: index >= 2,
  editable: index === 5,
}));

/** The home the Lights capture opens on its living room: five rooms, warm and coloured lamps. */
const ROOMS: [string, string, boolean][] = [
  ['bedroom', 'Bedroom', false],
  ['office', 'Home office', true],
  ['kitchen', 'Kitchen', true],
  ['living', 'Living room', true],
  ['terrace', 'Terrace', false],
];
const LAMPS: [string, string, string, boolean, number, string, number][] = [
  // id, name, room, on, brightness, colour, mirek
  ['bedside-left', 'Bedside left', 'bedroom', false, 30, '#ffc58f', 400],
  ['bedside-right', 'Bedside right', 'bedroom', false, 30, '#ffc58f', 400],
  ['desk', 'Desk lamp', 'office', true, 90, '#fff1d0', 233],
  ['shelf', 'Bookshelf', 'office', true, 35, '#c5b2ff', 350],
  ['counter', 'Worktop strip', 'kitchen', true, 85, '#fff6e5', 250],
  ['pendant', 'Table pendant', 'kitchen', true, 60, '#ffd8a8', 330],
  ['floor', 'Floor lamp', 'living', true, 65, '#ffd39b', 370],
  ['reading', 'Reading corner', 'living', true, 80, '#ffdeae', 340],
  ['tv', 'TV backlight', 'living', true, 40, '#6f86ff', 153],
  ['sideboard', 'Sideboard glow', 'living', true, 55, '#ff9f68', 450],
  ['ceiling', 'Ceiling', 'living', false, 100, '#fff1d0', 250],
  ['garland', 'Garland', 'terrace', false, 70, '#ffb85c', 450],
  ['wall', 'Wall light', 'terrace', false, 50, '#ffd39b', 400],
];

const lights: WorkbenchLights = {
  rooms: ROOMS.map(([id, name, on]) => ({
    id,
    name,
    kind: 'room',
    light_ids: LAMPS.filter(([, , room]) => room === id).map(([lamp]) => lamp),
    on,
    supports_color: true,
    mirek_min: 153,
    mirek_max: 500,
  })),
  lights: LAMPS.map(([id, name, room_id, on, brightness, color_hex, mirek]) => ({
    id,
    name,
    room_id,
    on,
    brightness,
    supports_color: true,
    color_hex,
    mirek,
    mirek_min: 153,
    mirek_max: 500,
    reachable: true,
  })),
  scenes: [
    { id: 'relax', name: 'Relax', room_id: 'living', active: true },
    { id: 'reading-scene', name: 'Reading', room_id: 'living', active: false },
    { id: 'movie', name: 'Movie night', room_id: 'living', active: false },
    { id: 'bright', name: 'Bright', room_id: 'living', active: false },
    { id: 'focus', name: 'Focus', room_id: 'office', active: true },
    { id: 'dinner', name: 'Dinner', room_id: 'kitchen', active: false },
  ],
};

const budgetFile: WorkbenchFileDetail = {
  ...files[3],
  owners: ['Alex Demo'],
  description: 'Revised launch estimate for Project Atlas.',
  created_at: '2026-10-09T12:00:00Z',
  ancestors: [{ id: 'capture-file-0', name: 'Project Atlas' }],
  in_my_drive: true,
  ancestors_truncated: false,
};

/** Exact endpoint fixtures: unknown API routes still fail the browser campaign. */
export function workflowScreenshotRoutes(): { url: string; json: unknown }[] {
  return [
    { url: '**/api/v1/workbench', json: availability },
    {
      url: '**/api/v1/workbench/mail/folders',
      json: {
        folders: [
          ...['inbox', 'starred', 'sent', 'drafts', 'spam', 'trash'].map(role => ({
            id: `system:${role}`,
            kind: 'system',
            role,
            name: null,
          })),
          { id: 'atlas', kind: 'user', role: null, name: 'Project Atlas' },
          { id: 'personal', kind: 'user', role: null, name: 'Personal' },
        ],
      },
    },
    {
      url: '**/api/v1/workbench/mail/counts*',
      json: { counts: { 'system:inbox': 3, atlas: 3 }, truncated: false },
    },
    {
      url: '**/api/v1/workbench/mail/messages?*',
      json: { items: mails, next_page_token: null, skipped: 0 },
    },
    { url: '**/api/v1/workbench/mail/message?*', json: message },
    { url: '**/api/v1/workbench/mail/message/html?*', json: { html: null, truncated: false } },
    {
      url: '**/api/v1/workbench/mail/message/unsubscribe?*',
      json: { web_url: null, mail_to: null, one_click: false },
    },
    {
      url: '**/api/v1/workbench/mail/conversation?*',
      json: { items: [mails[5], mails[0]], truncated: false },
    },
    { url: '**/api/v1/workbench/mail/signature', json: { text: 'Alex Demo', html: null } },
    { url: '**/api/v1/workbench/mail/read-state', json: { done: ['capture-mail-0'], failed: [] } },
    { url: '**/api/v1/tool-assists/mail/summary', json: summary },
    { url: '**/api/v1/workbench/calendar/calendars', json: { calendars } },
    { url: '**/api/v1/workbench/calendar/event?*', json: designReview },
    { url: '**/api/v1/workbench/search?*', json: toolsSearch },
    // The mails an open record was made from (ADR-369 amendment): none for these records.
    { url: '**/api/v1/workbench/record-sources?*', json: { items: [] } },
    {
      url: '**/api/v1/workbench/calendar/events?*',
      json: {
        calendars: calendars.map(calendar => ({
          calendar_id: calendar.id,
          events: events.filter(event => event.calendar_id === calendar.id),
          truncated: false,
          skipped: 0,
          error: null,
        })),
      },
    },
    {
      url: '**/api/v1/workbench/tasks/due?*',
      json: {
        tasks: tasks
          .filter(task => !task.completed)
          .map(task => ({ id: task.id, list_id: 'atlas', title: task.title, due: task.due })),
        truncated: false,
        failed: [],
      },
    },
    {
      url: '**/api/v1/workbench/tasks/lists*',
      json: {
        items: [
          { id: 'atlas', title: 'Project Atlas' },
          { id: 'personal', title: 'Personal' },
        ],
        next_page_token: null,
      },
    },
    {
      url: '**/api/v1/workbench/tasks/view*',
      json: {
        tasks: tasks
          .filter(task => !task.completed)
          .map(task => ({
            id: task.id,
            list_id: 'atlas',
            title: task.title,
            due: task.due,
            completed: false,
          })),
        truncated: false,
        failed: [],
      },
    },
    { url: '**/api/v1/workbench/tasks?*', json: { items: tasks, next_page_token: null } },
    { url: '**/api/v1/workbench/contacts?*', json: { items: contacts, next_page_token: null } },
    {
      url: '**/api/v1/workbench/contacts',
      json: { items: contacts, next_page_token: null, truncated: false },
    },
    { url: '**/api/v1/workbench/contacts/contact?*', json: contacts[0] },
    // The open contact has a relationship: the API answers the name that opens it.
    { url: '**/api/v1/relations/lookup/name?*', json: contacts[0].name },
    {
      url: '**/api/v1/workbench/contacts/member-of?*',
      json: {
        groups: [{ id: 'atlas', name: 'Project Atlas', count: GROUP_COUNTS.atlas, own: true }],
      },
    },
    {
      url: '**/api/v1/workbench/contacts/history?*',
      json: {
        mail: 'used',
        received: [
          { id: 'capture-mail-0', subject: MAIL_SUBJECT, at: '2026-10-12T07:10:00Z' },
          {
            id: 'capture-mail-5',
            subject: 'Re: Atlas launch — decisions for Monday',
            at: '2026-10-11T12:10:00Z',
            reply: 'answered',
          },
          {
            id: 'capture-history-2',
            subject: 'Revised launch checklist',
            at: '2026-10-09T15:42:00Z',
          },
        ],
        sent: [
          {
            id: 'capture-history-3',
            subject: 'Friday review — minutes and next steps',
            at: '2026-10-09T16:40:00Z',
            reply: 'reply_received',
          },
          { id: 'capture-history-4', subject: 'Budget questions', at: '2026-10-08T09:05:00Z' },
        ],
        calendar: 'used',
        organized_by_them: [
          {
            id: 'capture-event-0',
            title: 'Design review',
            at: '2026-10-12T08:00:00Z',
            day: '2026-10-12',
            all_day: false,
            calendar_id: 'atlas',
          },
          {
            id: 'capture-event-1',
            title: 'Project check-in',
            at: '2026-10-12T12:30:00Z',
            day: '2026-10-12',
            all_day: false,
            calendar_id: 'atlas',
          },
        ],
        organized_by_you: [
          {
            id: 'capture-event-6',
            title: 'Launch budget review',
            at: '2026-10-15T09:00:00Z',
            day: '2026-10-15',
            all_day: false,
            calendar_id: 'atlas',
          },
        ],
        shared: [],
        meetings_window_days: 720,
        meetings_cut: false,
        telephony: 'used',
        calls: [
          {
            id: 'capture-call-0',
            at: '2026-10-09T08:30:00Z',
            status: 'completed',
            outcome: 'objective_met',
            seconds: 214,
            purpose: 'Confirm the room for Monday’s design review',
          },
        ],
        calls_window: 500,
        calls_cut: false,
        sms: 'used',
        texts: [
          {
            id: 'capture-text-0',
            at: '2026-10-12T06:58:00Z',
            excerpt: 'On my way, I’ll bring the printed checklist.',
            truncated: false,
          },
        ],
        texts_window: 2000,
        texts_cut: false,
      },
    },
    {
      url: '**/api/v1/workbench/contacts/groups',
      json: {
        groups: [
          { id: 'atlas', name: 'Project Atlas', count: GROUP_COUNTS.atlas, own: true },
          { id: 'photo', name: 'Photography club', count: GROUP_COUNTS.photo, own: true },
          { id: 'family', name: 'Family', count: GROUP_COUNTS.family, own: true },
          { id: 'personal', name: 'Everyday', count: GROUP_COUNTS.personal, own: true },
        ],
        truncated: false,
      },
    },
    { url: '**/api/v1/workbench/files?*', json: { items: files, next_page_token: null } },
    { url: '**/api/v1/workbench/files', json: { items: files, next_page_token: null } },
    { url: '**/api/v1/workbench/files/quota', json: { used: 2400000000, total: 15000000000 } },
    { url: '**/api/v1/workbench/files/file?*', json: budgetFile },
    {
      url: '**/api/v1/workbench/files/preview?*',
      json: {
        sheets: [
          {
            name: 'Launch budget',
            cut: false,
            rows: [
              ['Item', 'Owner', 'Estimate (EUR)', 'Status'],
              ['Design and prototype', 'Sam Demo', '1800', 'Approved'],
              ['Supplier delivery', 'Morgan Demo', '1500', 'Date to confirm'],
              ['Photography workshop', 'Alex Demo', '600', 'Reserved'],
              ['Accessibility review', 'Sam Demo', '450', 'Complete'],
              ['Contingency', 'Alex Demo', '450', 'Available'],
              ['Total', '', '4800', 'Review on Monday'],
            ],
          },
        ],
      },
    },
    { url: '**/api/v1/workbench/lights', json: lights },
  ];
}

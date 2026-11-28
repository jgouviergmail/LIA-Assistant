/**
 * Pressed-not-disabled guard — a control is never disabled by the act it started.
 *
 * `disabled` put on a control WHILE IT HOLDS THE FOCUS makes the browser blur it and drop it
 * from the tab order: a keyboard user lands back on `<body>`. The control the person pressed is
 * exactly the one holding the focus while its act runs, and so is the field they pressed Enter in
 * (apps/web/CLAUDE.md, « a busy control is not a removed one »; owner rule 2026-11-26: nothing
 * ever loses the focus). Census of 2026-11-26: 177 such attributes in 76 files.
 *
 * So a `disabled` that names an act in flight — `saving`, `pending`, `submitting`, `busy`,
 * `loading`… — is refused on any element, unless it is DECLARED here with the reason it is not
 * the control that act started from (a Cancel beside the Confirm that is saving, a menu item
 * whose menu closed when it was chosen). A `Button` takes `isLoading`, a text field `readOnly`, a
 * checkbox or a confirmation `aria-disabled` and a refused change. `Select`, `Switch` and their
 * wrappers are held by `busy-not-disabled.guard.test.ts`, which this scan leaves to them. The
 * declaration only shrinks: a new `disabled` is refused, and so is an entry whose control is gone.
 * The scan reads the JSX tree (TypeScript's parser) and the IMPORT of each tag.
 */

import path from 'node:path';

import ts from 'typescript';
import { describe, expect, it } from 'vitest';

import { readSources } from '@/__tests__/source-scan';

/** The modules whose controls the busy-not-disabled guard holds (`busy`, never `disabled`). */
const HELD_ELSEWHERE: ReadonlySet<string> = new Set([
  'components/ui/select',
  'components/ui/switch',
  'components/workboard/GlyphSelect',
  'components/workboard/CategorySelect',
  'components/workboard/StatusSelect',
  'components/settings/llm-config/ReasoningWidget',
  'components/settings/FrequencyControls',
]);

/** A word saying an act is in flight, in an identifier or a property's name. */
const IN_FLIGHT_WORD =
  /^(saving|loading|pending|submitting|busy|working|sending|deleting|creating|updating|running|removing|connecting|disconnecting|reconnecting|testing|verifying|importing|exporting|uploading|resetting|generating|refreshing|reloading|mutating|inflight|reindexing|linking|unlinking|archiving|restoring|publishing|syncing|sharing|renaming|moving|copying|posting|fetching|processing|learning|forgetting|confirming|retrying|applying|approving|rejecting|cancelling|canceling|installing|uninstalling|purging|enrolling|signing|calling)$/i;

/** The words of an identifier: `savingHome` → saving, home; `isReindexing` → is, reindexing. */
function wordsOf(name: string): string[] {
  return name
    .replace(/([a-z0-9])([A-Z])/g, '$1 $2')
    .replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2')
    .split(/[^A-Za-z0-9]+/)
    .filter(Boolean);
}

/**
 * Whether a name says an act is in flight: one of its words does (`addBusy`, `savingHome`), or two
 * of them together (`inFlight`).
 */
function namesInFlight(name: string): boolean {
  const words = wordsOf(name);
  return words.some(
    (word, index) =>
      IN_FLIGHT_WORD.test(word) || (index > 0 && IN_FLIGHT_WORD.test(`${words[index - 1]}${word}`))
  );
}

/** The module under `src/` an import names, whether by the `@/` alias or by a relative path. */
function importedModule(importer: string, specifier: string): string {
  if (specifier.startsWith('@/')) return specifier.slice(2);
  if (!specifier.startsWith('.')) return specifier;
  return path.posix.join(path.posix.dirname(importer), specifier);
}

/**
 * Whether an expression passes on the values it names (`busy || managing`, `!ready`,
 * `state.saving`): a call, a function or a literal object computes something else.
 */
function passesOn(expression: ts.Expression): boolean {
  if (ts.isIdentifier(expression)) return true;
  // `state.saving` passes on what `state` holds; `rows.find(…).saving` what a call computed.
  if (ts.isPropertyAccessExpression(expression)) return passesOn(expression.expression);
  if (ts.isParenthesizedExpression(expression) || ts.isPrefixUnaryExpression(expression)) {
    return passesOn(
      ts.isParenthesizedExpression(expression) ? expression.expression : expression.operand
    );
  }
  if (ts.isBinaryExpression(expression))
    return passesOn(expression.left) || passesOn(expression.right);
  if (ts.isConditionalExpression(expression)) {
    return passesOn(expression.whenTrue) || passesOn(expression.whenFalse);
  }
  return false;
}

/**
 * What each `const` of a file holds, by its name, where it passes a value on: every declaration of
 * the name, since two functions may each declare their own.
 */
function constantsOf(source: ts.SourceFile): Map<string, ts.Expression[]> {
  const constants = new Map<string, ts.Expression[]>();
  const visit = (node: ts.Node) => {
    if (
      ts.isVariableDeclaration(node) &&
      ts.isIdentifier(node.name) &&
      node.initializer &&
      passesOn(node.initializer) &&
      ts.isVariableDeclarationList(node.parent) &&
      (node.parent.flags & ts.NodeFlags.Const) !== 0
    ) {
      constants.set(node.name.text, [...(constants.get(node.name.text) ?? []), node.initializer]);
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return constants;
}

/**
 * Whether an expression names an act in flight anywhere in it, through the file's constants
 * (`const blocked = busy || managing` names one).
 */
function namesAnActInFlight(
  expression: ts.Expression,
  constants: ReadonlyMap<string, readonly ts.Expression[]>,
  followed: ReadonlySet<string> = new Set()
): boolean {
  let found = false;
  const visit = (node: ts.Node) => {
    if (found) return;
    if (ts.isStringLiteral(node)) {
      // A state compared by its value: `status === 'saving'`.
      found = IN_FLIGHT_WORD.test(node.text);
    } else if (ts.isIdentifier(node)) {
      // A property's NAME is read as words (`post.pending`), never as the constant it spells.
      const named = ts.isPropertyAccessExpression(node.parent) && node.parent.name === node;
      const held = named || followed.has(node.text) ? [] : (constants.get(node.text) ?? []);
      const next = new Set([...followed, node.text]);
      found =
        namesInFlight(node.text) ||
        held.some(initializer => namesAnActInFlight(initializer, constants, next));
    } else ts.forEachChild(node, visit);
  };
  visit(expression);
  return found;
}

/** One `disabled` naming an act in flight. */
interface Found {
  /** `file | <Tag> | expression`: what a declaration names. */
  readonly key: string;
  /** `file:line`, for the report. */
  readonly at: string;
}

/**
 * Every `disabled` attribute of a file that names an act in flight.
 *
 * @param relative - The file, as the report names it.
 * @param text - Its TSX source.
 * @returns One entry per attribute, in source order.
 */
export function disabledByAnActInFlight(relative: string, text: string): Found[] {
  const source = ts.createSourceFile(
    relative,
    text,
    ts.ScriptTarget.Latest,
    true,
    ts.ScriptKind.TSX
  );
  const leftToOthers = new Set<string>();
  for (const statement of source.statements) {
    if (!ts.isImportDeclaration(statement) || !ts.isStringLiteral(statement.moduleSpecifier)) {
      continue;
    }
    if (!HELD_ELSEWHERE.has(importedModule(relative, statement.moduleSpecifier.text))) continue;
    const bindings = statement.importClause?.namedBindings;
    if (bindings && ts.isNamedImports(bindings)) {
      for (const element of bindings.elements) leftToOthers.add(element.name.text);
    }
  }
  const constants = constantsOf(source);
  const found: Found[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isJsxOpeningElement(node) || ts.isJsxSelfClosingElement(node)) {
      const tag = node.tagName.getText(source);
      if (!leftToOthers.has(tag)) {
        for (const property of node.attributes.properties) {
          if (!ts.isJsxAttribute(property) || property.name.getText(source) !== 'disabled') {
            continue;
          }
          const initializer = property.initializer;
          const expression =
            initializer && ts.isJsxExpression(initializer) ? initializer.expression : undefined;
          if (!expression || !namesAnActInFlight(expression, constants)) continue;
          const line = source.getLineAndCharacterOfPosition(property.getStart(source)).line + 1;
          found.push({
            key: `${relative} | <${tag}> | ${expression.getText(source).replace(/\s+/g, ' ')}`,
            at: `${relative}:${line}`,
          });
        }
      }
    }
    ts.forEachChild(node, visit);
  };
  visit(source);
  return found;
}

/**
 * Every `disabled` left naming an act in flight, and why it is not the control that act started
 * from. SHRINK-ONLY: remove an entry with its control; never add one for the pressed control.
 */
const OTHER =
  'not the control the act started from: a Cancel, a Back or a sibling beside the one that is sending, which keeps the focus with `isLoading`';
const FIELD_BESIDE =
  'a field beside the button whose press started the act: no form, so Enter sends nothing, and the focus is on that button';
const MENU =
  'a menu item: its menu closed when it was chosen and gave the focus back to its trigger';
const FIRST_LOAD =
  'the first read only: disabled from the first render, before anything can hold the focus; a retry takes `isLoading`';
const READ_BACK =
  'a verdict read back from the record cannot be given again; one given in this bubble stays focusable (`aria-disabled`)';
const COMMENT_SEND =
  'the comment row appears while the verdict saves, the focus on the thumb, and its own click closes the row first: `aria-disabled` would let that click close it unsent';
const SAYS_ITSELF =
  'the pressed control says its own state (a phase icon and a status line, a spinner and its label), and the primitive keeps the focus it holds with its press handlers silenced (`held-disabled`)';
const OPENS_A_FORM =
  'it opens a form and starts no act: the act in flight is another control’s, whose own button says it';
const FIELDSET_DEBT =
  'DEBT: a fieldset whose fields come from components that cannot be read-only yet; give them `readOnly`/`busy`, then remove this entry';

const DECLARED: Readonly<Record<string, { readonly times: number; readonly reason: string }>> = {
  'components/auth/StepUpDialog.tsx | <Button> | busy': { times: 1, reason: OTHER },
  'components/auth/login-form.tsx | <Button> | isLoading': { times: 1, reason: OTHER },
  'components/chat/ApplicationPersonalMCPConfigurationCard.tsx | <fieldset> | busy': {
    times: 1,
    reason: FIELDSET_DEBT,
  },
  'components/chat/ChatInput.tsx | <Button> | isButtonDisabled || (showSendMode && !hasMessage)': {
    times: 1,
    reason: SAYS_ITSELF,
  },
  'components/chat/ConversationCreateDialog.tsx | <Button> | busy': { times: 1, reason: OTHER },
  'components/chat/ConversationRetirementConfirm.tsx | <AlertDialogCancel> | busy': {
    times: 1,
    reason: OTHER,
  },
  'components/chat/HitlActionCard.tsx | <Button> | submitting': { times: 1, reason: OTHER },
  'components/chat/ProactiveFeedbackButtons.tsx | <ActionChipButton> | decided && !isSubmitting': {
    times: 1,
    reason: READ_BACK,
  },
  'components/chat/ResponseFeedbackButtons.tsx | <button> | isSubmitting': {
    times: 1,
    reason: COMMENT_SEND,
  },
  'components/connectors/BulkReconnectDialog.tsx | <Button> | busy': { times: 1, reason: OTHER },
  'components/email-share/EmailShareDialog.tsx | <Button> | sending': { times: 1, reason: OTHER },
  'components/focus/FocusRecap.tsx | <Button> | busy': { times: 2, reason: OTHER },
  'components/focus/FocusSaved.tsx | <Button> | blocked': { times: 2, reason: OPENS_A_FORM },
  'components/meetings/MeetingImportDialog.tsx | <Input> | sending': {
    times: 1,
    reason: FIELD_BESIDE,
  },
  'components/meetings/MeetingImportDialog.tsx | <Input> | sending || !chosen': {
    times: 1,
    reason: FIELD_BESIDE,
  },
  'components/notifications/NotificationPrompt.tsx | <Button> | isLoading': {
    times: 1,
    reason: OTHER,
  },
  'components/onboarding/OnboardingTutorial.tsx | <Button> | isLoading': {
    times: 2,
    reason: OTHER,
  },
  'components/onboarding/pages/Page7Examples.tsx | <Button> | isLoading': {
    times: 1,
    reason: OTHER,
  },
  'components/peers/ShareImageDialog.tsx | <Button> | sending': { times: 1, reason: OTHER },
  'components/settings/AdminSkillsSection.tsx | <Button> | loading': {
    times: 2,
    reason: FIRST_LOAD,
  },
  'components/settings/AdminUsageLimitsEditModal.tsx | <Button> | saving': {
    times: 1,
    reason: OTHER,
  },
  'components/settings/DeviceSessionsSettings.tsx | <AlertDialogCancel> | busy': {
    times: 2,
    reason: OTHER,
  },
  'components/settings/ImportFromUrlDialog.tsx | <Button> | importing': { times: 1, reason: OTHER },
  'components/settings/InterestsSettings.tsx | <AlertDialogCancel> | deleting': {
    times: 1,
    reason: OTHER,
  },
  'components/settings/InterestsSettings.tsx | <Button> | creating': { times: 1, reason: OTHER },
  'components/settings/InterestsSettings.tsx | <Button> | updating': { times: 1, reason: OTHER },
  'components/settings/LiveModeSettings.tsx | <Button> | saving': { times: 1, reason: OTHER },
  'components/settings/LiveModeSettings.tsx | <LiveBudgetField> | saving': {
    times: 1,
    reason: FIELD_BESIDE,
  },
  'components/settings/LiveModeSettings.tsx | <LiveDurationFields> | saving': {
    times: 1,
    reason: FIELD_BESIDE,
  },
  'components/settings/LiveModeSettings.tsx | <ModelSelect> | saving': {
    times: 1,
    reason: FIELD_BESIDE,
  },
  'components/settings/LiveModeSettings.tsx | <VoiceSelect> | saving': {
    times: 1,
    reason: FIELD_BESIDE,
  },
  'components/settings/MemorySettings.tsx | <AlertDialogCancel> | deleting': {
    times: 1,
    reason: OTHER,
  },
  'components/settings/MemorySettings.tsx | <Button> | creating': { times: 1, reason: OTHER },
  'components/settings/MemorySettings.tsx | <Button> | updating': { times: 1, reason: OTHER },
  'components/settings/PasswordSettings.tsx | <AlertDialogCancel> | busy': {
    times: 1,
    reason: OTHER,
  },
  'components/settings/SectionToolbar.tsx | <DropdownMenuItem> | action.disabled || action.loading':
    { times: 1, reason: MENU },
  'components/settings/TotpSettings.tsx | <AlertDialogCancel> | busy': { times: 2, reason: OTHER },
  'components/settings/TotpSettings.tsx | <Button> | busy': { times: 1, reason: OTHER },
  'components/settings/TotpSettings.tsx | <Input> | busy': { times: 1, reason: FIELD_BESIDE },
  'components/settings/connectors/AppleCredentialForm.tsx | <Input> | connecting': {
    times: 2,
    reason: FIELD_BESIDE,
  },
  'components/settings/connectors/BulkConnectAccountDialog.tsx | <Button> | busy': {
    times: 1,
    reason: OTHER,
  },
  'components/settings/connectors/BulkConnectAccountDialog.tsx | <input> | busy': {
    times: 2,
    reason: FIELD_BESIDE,
  },
  'components/settings/weather-alerts/WeatherAlertRulesSection.tsx | <Button> | !actsOpen || full || alerts.saving':
    { times: 1, reason: OTHER },
  'components/spaces/DriveFolderPickerDialog.tsx | <Button> | loading': { times: 1, reason: OTHER },
  'components/ui/row-actions.tsx | <DropdownMenuItem> | action.disabled || action.loading': {
    times: 1,
    reason: MENU,
  },
  'components/voice-toggle.tsx | <DropdownMenuCheckboxItem> | disabled || state.isLoading || liveOpen':
    { times: 1, reason: MENU },
  'components/voice/VoiceModeBadge.tsx | <Button> | isDisabled': { times: 1, reason: SAYS_ITSELF },
  'components/workbench/tasks/TaskDetailFields.tsx | <NativeSelect> | busy': {
    times: 1,
    reason: OTHER,
  },
  'components/workbench/tasks/TaskSelectionBar.tsx | <DropdownMenuItem> | busy': {
    times: 1,
    reason: MENU,
  },
  'features/world/WorldConversationDirectory.tsx | <Button> | busy': { times: 1, reason: OTHER },
  'features/world/WorldConversationDirectory.tsx | <Button> | busy || !publicState.available': {
    times: 1,
    reason: OTHER,
  },
  'features/world/WorldHomeControls.tsx | <HomeButton> | !enabled || !verified || (!value && home.loading)':
    { times: 1, reason: FIRST_LOAD },
  'features/world/WorldMessagePanel.tsx | <Button> | busy': { times: 1, reason: OTHER },
};

const SOURCES = readSources(file => file.relative.endsWith('.tsx') && !file.isTest).filter(file =>
  file.text.includes('disabled')
);
const FOUND = SOURCES.flatMap(file => disabledByAnActInFlight(file.relative, file.text));

function counted(found: readonly Found[]): Map<string, number> {
  const times = new Map<string, number>();
  for (const { key } of found) times.set(key, (times.get(key) ?? 0) + 1);
  return times;
}

describe('a control is never disabled by the act it started', () => {
  it('reads the tree it guards', () => {
    expect(SOURCES.length).toBeGreaterThan(100);
  });

  it('refuses a `disabled` naming an act in flight that nobody declared', () => {
    const times = counted(FOUND);
    const undeclared = FOUND.filter(
      ({ key }) => (times.get(key) ?? 0) > (DECLARED[key]?.times ?? 0)
    ).map(({ key, at }) => `${at} — ${key}`);

    expect(undeclared).toEqual([]);
  });

  it('only shrinks: a declaration whose control is gone is removed', () => {
    const times = counted(FOUND);
    const stale = Object.entries(DECLARED)
      .filter(([key, declared]) => (times.get(key) ?? 0) < declared.times)
      .map(([key, declared]) => `${key}: declared ${declared.times}, found ${times.get(key) ?? 0}`);

    expect(stale).toEqual([]);
  });

  it('gives every declaration its reason', () => {
    for (const [key, declared] of Object.entries(DECLARED)) {
      expect(declared.reason.length, key).toBeGreaterThan(20);
    }
  });
});

describe('the scan reads names and imports, not spellings', () => {
  const scan = (text: string) =>
    disabledByAnActInFlight('fixture.tsx', text).map(found => found.key);

  it('sees a button disabled while its own save runs', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Save = ({ saving }: { saving: boolean }) => <Button disabled={saving} />;
    `;
    expect(scan(text)).toEqual(['fixture.tsx | <Button> | saving']);
  });

  it('sees an act in flight behind a property, inside a condition', () => {
    const text = `
      export const Field = ({ post, empty }: { post: { pending: boolean }; empty: boolean }) => (
        <input disabled={empty || post.pending} />
      );
    `;
    expect(scan(text)).toEqual(['fixture.tsx | <input> | empty || post.pending']);
  });

  it('leaves a state that is not an act alone', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Next = ({ last, hasMore }: { last: boolean; hasMore: boolean }) => (
        <Button disabled={last || !hasMore} />
      );
    `;
    expect(scan(text)).toEqual([]);
  });

  it('reads the words of a compound name', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Home = ({ savingHome, addBusy }: { savingHome: boolean; addBusy: boolean }) => (
        <>
          <Button disabled={savingHome} />
          <Button disabled={addBusy} />
        </>
      );
    `;
    expect(scan(text)).toEqual([
      'fixture.tsx | <Button> | savingHome',
      'fixture.tsx | <Button> | addBusy',
    ]);
  });

  it('follows a constant to the act it names', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Library = ({ busy, managing }: { busy: boolean; managing: boolean }) => {
        const blocked = busy || managing;
        const held = blocked;
        return <Button disabled={held} />;
      };
    `;
    expect(scan(text)).toEqual(['fixture.tsx | <Button> | held']);
  });

  it('never follows a constant computed by a call', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Bulk = ({ busy }: { busy: boolean }) => {
        const connect = useConnect({ busy });
        return <Button disabled={!connect.ready} />;
      };
    `;
    expect(scan(text)).toEqual([]);
  });

  it('never reads a property name as the constant it spells, nor a call’s property', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const Key = ({ inputs, rows, pending }: Props) => {
        const type = rows.find(row => row.id === pending)?.connector_type;
        return <Button disabled={!inputs[row.type]?.trim()} />;
      };
    `;
    expect(scan(text)).toEqual([]);
  });

  it('reads two words that say it together, a compared state, and every constant of a name', () => {
    const text = `
      import { Button } from '@/components/ui/button';
      export const One = ({ inFlight }: { inFlight: boolean }) => <Button disabled={inFlight} />;
      export const Two = ({ status }: { status: string }) => (
        <Button disabled={status === 'saving'} />
      );
      export const Three = ({ open }: { open: boolean }) => {
        const blocked = open;
        return <Button disabled={blocked} />;
      };
      export const Four = ({ busy }: { busy: boolean }) => {
        const blocked = busy;
        return <Button disabled={blocked} />;
      };
    `;
    expect(scan(text)).toEqual([
      'fixture.tsx | <Button> | inFlight',
      "fixture.tsx | <Button> | status === 'saving'",
      'fixture.tsx | <Button> | blocked',
      'fixture.tsx | <Button> | blocked',
    ]);
  });

  it('never reads a word inside another one', () => {
    const text = `
      export const Row = ({ padding, missing }: { padding: boolean; missing: boolean }) => (
        <button disabled={padding || missing} />
      );
    `;
    expect(scan(text)).toEqual([]);
  });

  it('leaves the lists and switches to their own guard, whatever their local name', () => {
    const text = `
      import { Switch as Toggle } from '@/components/ui/switch';
      export const Row = ({ saving }: { saving: boolean }) => <Toggle disabled={saving} />;
    `;
    expect(scan(text)).toEqual([]);
  });
});

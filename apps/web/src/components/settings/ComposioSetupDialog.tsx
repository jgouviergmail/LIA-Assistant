'use client';

import { useId, useState, type FormEvent } from 'react';
import type { TFunction } from 'i18next';

import { CopyValueField } from '@/components/settings/CopyValueField';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Disclosure } from '@/components/ui/disclosure';
import { FormSection } from '@/components/ui/form-section';
import { Input } from '@/components/ui/input';
import { OptionCard } from '@/components/ui/option-card';
import { ReadFailure } from '@/components/ui/read-failure';
import { Skeleton } from '@/components/ui/skeleton';
import { useApplicationAccountToast } from '@/hooks/useApplicationAccountToast';
import { useComposioActions, useComposioSetup } from '@/hooks/useComposio';
import {
  composioFailureMessage,
  composioRefusalOf,
  composioSetupFieldLabel,
  composioSetupModeLabel,
  type ComposioSetupField,
  type ComposioSetupForm,
  type ComposioSetupScheme,
} from '@/lib/composio';
import { KeyRound, LogIn, SlidersHorizontal } from '@/lib/icons';

const PREFIX = 'settings.mcp.composio.setup';

interface Props {
  /** The toolkit whose project auth config is created. */
  slug: string;
  /** Its name (the title). */
  name: string;
  ownerId: string | undefined;
  /** The config exists (created here or already there): the connection may proceed. */
  onReady: () => void;
  onClose: () => void;
  t: TFunction;
}

/** The form, once the toolkit said what it asks: at least one way to set it up. */
interface SetupFormProps extends Props {
  schemes: ComposioSetupScheme[];
}

/** The values a scheme starts with: a required field's default, typed over or kept. */
function initialValues(scheme: ComposioSetupScheme): Record<string, string> {
  return Object.fromEntries(
    scheme.fields
      .filter(field => field.required && field.default)
      .map(field => [field.name, field.default ?? ''])
  );
}

/** A scheme's fields: the ones it requires, then the ones it may take (vendor order kept). */
function splitFields(scheme: ComposioSetupScheme) {
  return {
    required: scheme.fields.filter(field => field.required),
    optional: scheme.fields.filter(field => !field.required),
  };
}

/** The required fields still empty, by name: each says it, nothing is sent. */
function emptyRequired(fields: ComposioSetupField[], values: Record<string, string>): string[] {
  return fields.filter(field => !values[field.name]?.trim()).map(field => field.name);
}

interface SetupInputProps {
  field: ComposioSetupField;
  value: string;
  error?: string;
  onChange: (value: string) => void;
  t: TFunction;
}

function SetupInput({ field, value, error, onChange, t }: SetupInputProps) {
  const hintId = useId();
  return (
    <div className="space-y-1.5">
      <Input
        label={composioSetupFieldLabel(field, t).text}
        type={field.secret ? 'password' : 'text'}
        value={value}
        onChange={event => onChange(event.target.value)}
        required={field.required}
        autoComplete="off"
        spellCheck={false}
        // An optional value left empty is the vendor's default, shown, never typed for them.
        placeholder={field.required ? undefined : (field.default ?? undefined)}
        error={error}
        aria-describedby={field.description ? hintId : undefined}
      />
      {field.description && (
        // The vendor's words: English, said so for a screen reader's voice.
        <p id={hintId} lang="en" className="text-xs text-muted-foreground">
          {field.description}
        </p>
      )}
    </div>
  );
}

/** The ways a toolkit may be set up, when it offers more than one. */
function SchemeChoice({
  schemes,
  current,
  onChoose,
  t,
}: {
  schemes: ComposioSetupScheme[];
  current: string;
  onChoose: (scheme: ComposioSetupScheme) => void;
  t: TFunction;
}) {
  return (
    <FormSection icon={LogIn} title={t(`${PREFIX}.scheme`)} className="space-y-2">
      {schemes.map(item => {
        const mode = composioSetupModeLabel(item.mode, t);
        return (
          <OptionCard
            key={item.mode}
            type="button"
            selected={item.mode === current}
            announce="current"
            title={mode.title}
            description={mode.description ?? undefined}
            onClick={() => onChoose(item)}
          />
        );
      })}
    </FormSection>
  );
}

/** What to do at the provider before typing anything: the app, its redirect address. */
function SetupSteps({
  scheme,
  slug,
  name,
  t,
}: {
  scheme: ComposioSetupScheme;
  slug: string;
  name: string;
  t: TFunction;
}) {
  return (
    <ol className="list-decimal space-y-3 pl-5 text-sm">
      <li>{t(`${PREFIX}.step_app`, { name })}</li>
      {scheme.redirect_uri && (
        <li className="space-y-2">
          <p>{t(`${PREFIX}.step_redirect`)}</p>
          <CopyValueField
            id={`composio-setup-redirect-${slug}`}
            label={t(`${PREFIX}.redirect_label`)}
            value={scheme.redirect_uri}
            copyLabel={t(`${PREFIX}.redirect_copy`)}
            copiedMessage={t(`${PREFIX}.redirect_copied`)}
          />
        </li>
      )}
      <li>{t(`${PREFIX}.step_values`)}</li>
    </ol>
  );
}

/** The values of one scheme, checked here, then sent once. */
function SetupForm({ schemes, slug, name, ownerId, onReady, onClose, t }: SetupFormProps) {
  const actions = useComposioActions();
  const toast = useApplicationAccountToast(ownerId);
  const [mode, setMode] = useState(schemes[0].mode);
  const scheme = schemes.find(item => item.mode === mode) ?? schemes[0];
  const [values, setValues] = useState(() => initialValues(scheme));
  const [missing, setMissing] = useState<ReadonlySet<string>>(new Set());
  const [saving, setSaving] = useState(false);
  const { required, optional } = splitFields(scheme);

  const choose = (next: ComposioSetupScheme) => {
    if (saving || next.mode === scheme.mode) return;
    setMode(next.mode);
    setValues(initialValues(next));
    setMissing(new Set());
  };
  const type = (field: string, value: string) => {
    setValues(current => ({ ...current, [field]: value }));
    if (value.trim()) setMissing(current => new Set([...current].filter(f => f !== field)));
  };
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (saving) return;
    const empty = emptyRequired(required, values);
    if (empty.length > 0) {
      setMissing(new Set(empty));
      return;
    }
    setSaving(true);
    try {
      await actions.createSetup(slug, scheme.mode, values);
      toast.success(t(`${PREFIX}.created`, { name }));
      onReady();
    } catch (error) {
      // Already there (a creation whose answer was lost may have landed): the goal is met.
      if (composioRefusalOf(error) === 'COMPOSIO_SETUP_EXISTS') {
        toast.info(t(`${PREFIX}.already`, { name }));
        onReady();
      } else {
        toast.error(composioFailureMessage(error, t));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <form
      className="min-w-0 space-y-5"
      data-selection-assist="off"
      noValidate
      onSubmit={event => void submit(event)}
    >
      {schemes.length > 1 && (
        <SchemeChoice schemes={schemes} current={scheme.mode} onChoose={choose} t={t} />
      )}
      <SetupSteps scheme={scheme} slug={slug} name={name} t={t} />
      <div className="space-y-4">
        {required.map(field => (
          <SetupInput
            key={field.name}
            field={field}
            value={values[field.name] ?? ''}
            error={missing.has(field.name) ? t(`${PREFIX}.required`) : undefined}
            onChange={value => type(field.name, value)}
            t={t}
          />
        ))}
      </div>
      {optional.length > 0 && (
        <Disclosure
          icon={SlidersHorizontal}
          title={t(`${PREFIX}.more`)}
          description={t(`${PREFIX}.more_hint`)}
          surface="nested"
        >
          <div className="space-y-4">
            {optional.map(field => (
              <SetupInput
                key={field.name}
                field={field}
                value={values[field.name] ?? ''}
                onChange={value => type(field.name, value)}
                t={t}
              />
            ))}
          </div>
        </Disclosure>
      )}
      <Alert variant="info">
        <Alert.Icon variant="info" />
        <Alert.Content>{t(`${PREFIX}.privacy`)}</Alert.Content>
      </Alert>
      <DialogFooter>
        <Button type="button" variant="outline" onClick={onClose}>
          {t('common.cancel')}
        </Button>
        <Button type="submit" isLoading={saving}>
          {t(`${PREFIX}.save`)}
        </Button>
      </DialogFooter>
    </form>
  );
}

/** What the toolkit's answer calls for: connect, nothing to set up from here, or the form. */
function SetupBody({ form, ...props }: Props & { form: ComposioSetupForm }) {
  const { name, onReady, onClose, t } = props;
  if (form.configured) {
    return (
      <div className="space-y-4">
        <p className="text-sm">{t(`${PREFIX}.already`, { name })}</p>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>
            {t('common.cancel')}
          </Button>
          <Button onClick={onReady}>{t(`${PREFIX}.connect`)}</Button>
        </DialogFooter>
      </div>
    );
  }
  if (form.schemes.length === 0) {
    return <p className="text-sm text-muted-foreground">{t(`${PREFIX}.none`, { name })}</p>;
  }
  return <SetupForm schemes={form.schemes} {...props} />;
}

/**
 * Create a toolkit's auth config in the person's own Composio project (ADR-413).
 *
 * A toolkit no Composio-managed app serves connects through the person's OWN OAuth
 * application: the steps say what to create at the provider and the address to register
 * there; the person types its values, which leave in one request to Composio — kept,
 * logged and shown back nowhere by LIA, and cleared with this dialog. Nothing here is
 * offered to the selection assist. Mount it only while open.
 */
export function ComposioSetupDialog(props: Props) {
  const { slug, name, onClose, t } = props;
  const setup = useComposioSetup(slug);
  return (
    <Dialog open onOpenChange={open => !open && onClose()}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <KeyRound className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
            {t(`${PREFIX}.title`, { name })}
          </DialogTitle>
          <DialogDescription>{t(`${PREFIX}.description`, { name })}</DialogDescription>
        </DialogHeader>
        {!setup.data && setup.loading && (
          <div className="space-y-2">
            <Skeleton className="h-20 w-full" label={t(`${PREFIX}.loading`)} />
            <Skeleton className="h-11 w-full" />
          </div>
        )}
        <ReadFailure
          reads={[setup]}
          message={composioFailureMessage(setup.error, t)}
          retryLabel={t('common.retry')}
          onRecovered={() => undefined}
        />
        {setup.data && <SetupBody form={setup.data} {...props} />}
      </DialogContent>
    </Dialog>
  );
}

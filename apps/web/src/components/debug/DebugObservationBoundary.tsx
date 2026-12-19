'use client';

import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog';
import { Activity, TriangleAlert, X } from '@/lib/icons';
import { cn } from '@/lib/utils';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { ObservationView } from './ObservationView';
import { JevObservation } from './JevObservation';
import type { ObservationScope } from './contract';
import { useDebugPanelControls } from './visibility';
import { useDebugObservation } from './hooks/useDebugObservation';
import { useJevObservation } from './hooks/useJevObservation';
import { ResizableDebugPanel } from './ResizableDebugPanel';

/** Heavy modules, requests and retained data start inside this visible owner only. */
export function DebugObservationBoundary({
  ownerId,
  scope,
}: {
  ownerId: string;
  scope: ObservationScope;
}) {
  const controls = useDebugPanelControls();
  const observation = useDebugObservation(ownerId, scope);
  const nativeObservation = useJevObservation(scope);
  const { t } = useTranslation();
  const [tab, setTab] = useState('chat');
  const content = (
    <Tabs value={tab} onValueChange={setTab} className="flex min-h-0 flex-1 flex-col">
      <TabsList
        className={cn('mt-2 grid h-auto shrink-0 grid-cols-2', controls.desktop && 'mx-4')}
        aria-label={t('chat.debug_panel.title')}
      >
        <TabsTrigger value="chat" className="min-h-10">
          {t('chat.debug_panel.observation.execution')}
        </TabsTrigger>
        <TabsTrigger value="jev" className="min-h-10">
          {t('chat.debug_panel.jev.title')}
          {nativeObservation.status === 'unavailable' && (
            <>
              <TriangleAlert className="h-3.5 w-3.5 text-warning" aria-hidden="true" />
              <span className="sr-only">{t('chat.debug_panel.observation.unavailable')}</span>
            </>
          )}
        </TabsTrigger>
      </TabsList>
      <TabsContent
        forceMount
        hidden={tab !== 'chat'}
        value="chat"
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
      >
        <ObservationView
          observation={observation}
          className={controls.desktop ? undefined : 'px-0'}
        />
      </TabsContent>
      <TabsContent
        forceMount
        hidden={tab !== 'jev'}
        value="jev"
        className="min-h-0 flex-1 overflow-y-auto overscroll-contain"
      >
        <JevObservation
          observation={nativeObservation}
          events={observation.state.events}
          className={controls.desktop ? undefined : 'px-0'}
        />
      </TabsContent>
    </Tabs>
  );
  if (!controls.desktop)
    return (
      <Dialog open onOpenChange={controls.setOpen}>
        <DialogContent id={controls.panelId} className="flex h-[85dvh] flex-col gap-2 p-4">
          <DialogTitle className="flex items-center gap-2 pr-10">
            <Activity className="h-5 w-5 shrink-0 text-primary" aria-hidden="true" />
            {t('chat.debug_panel.title')}
          </DialogTitle>
          <DialogDescription className="sr-only">
            {t('chat.debug_panel.observation.partial')}
          </DialogDescription>
          {content}
        </DialogContent>
      </Dialog>
    );
  return (
    <ResizableDebugPanel>
      <aside
        id={controls.panelId}
        aria-label={t('chat.debug_panel.title')}
        className="flex h-full flex-col"
      >
        <header className="flex items-center justify-between gap-2 border-b bg-muted/30 px-4 py-2">
          <h2 className="flex items-center gap-2 text-sm font-semibold">
            <Activity className="h-4 w-4 text-primary" aria-hidden="true" />
            {t('chat.debug_panel.title')}
          </h2>
          <Button
            variant="ghost"
            size="icon"
            aria-label={t('common.close')}
            onClick={() => controls.setOpen(false)}
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </Button>
        </header>
        {content}
      </aside>
    </ResizableDebugPanel>
  );
}

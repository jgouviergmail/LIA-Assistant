'use client';

import {
  useCallback,
  useContext,
  useMemo,
  useRef,
  useState,
  type ComponentPropsWithoutRef,
} from 'react';
import type { ExtraProps } from 'react-markdown';
import { useTranslation } from 'react-i18next';
import { ExternalLink, LocateFixed } from '@/lib/icons';
import { AppConfigSeedContext } from '@/hooks/useAppConfig';
import { usePaidMap } from '@/hooks/usePaidMap';
import { AuthContext } from '@/lib/auth';
import { useAnswerPart } from '@/hooks/useAnswerPart';
import { CONVERSATION_MESSAGES } from '@/lib/answer-origins';
import {
  LOCATION_MAP_MAX_CHARS,
  locationMapPresentation,
  locationMapSchema,
  type LocationMapData,
} from '@/lib/location-map-data';
import { jsonText } from '@/lib/server-answer';
import { placeMapOffer } from '@/lib/place-map-offer';
import { MapReportFailure } from './markdown-route-map';
import { hasSearchMatch } from './markdown-search-matches';
import { MapDetailsPopup, type MapPopupTarget } from './map-details-popup';
import { PaidMapOffer } from './paid-map-offer';

type Props = ComponentPropsWithoutRef<'div'> & ExtraProps & { 'data-location-map'?: string };

/** A location enhancement owns only received address facts and one admitted map. */
export function MarkdownLocationMap({
  node,
  children,
  'data-location-map': wire,
  ...props
}: Props) {
  const data = useAnswerPart(
    locationMapSchema,
    useMemo(() => jsonText(wire, LOCATION_MAP_MAX_CHARS), [wire]),
    { ...CONVERSATION_MESSAGES, part: 'location_map' }
  );
  const owner = useContext(AuthContext)?.user?.id ?? null;
  return (
    <div {...props}>
      {data && !hasSearchMatch(node) ? (
        <LocationMap key={`${owner}:${wire}`} data={data} owner={owner}>
          {children}
        </LocationMap>
      ) : (
        children
      )}
    </div>
  );
}

function LocationMap({
  data,
  owner,
  children,
}: {
  data: LocationMapData;
  owner: string | null;
  children: React.ReactNode;
}) {
  const { t, i18n } = useTranslation();
  const config = useContext(AppConfigSeedContext);
  const projection = useMemo(() => locationMapPresentation(data), [data]);
  const point = projection.places[0];
  const choice = useRef<HTMLButtonElement>(null);
  const [popup, setPopup] = useState<MapPopupTarget | null>(null);
  const cost = placeMapOffer(config, owner, true, i18n.language);
  const { state, reportFailed, element, sentinel, controller, explicit, activate, retryReport } =
    usePaidMap({
      purpose: 'places',
      offered: cost !== null,
      prepare: async grant => {
        const native = await import('@/lib/google-place-map');
        return { native, ...(await native.loadPlaceMaps(grant.api_key)) };
      },
      mount: (prepared, element, grant, failure, construct) =>
        prepared.native.mountPlaceMap(
          prepared.maps,
          prepared.marker,
          element,
          projection,
          grant.map_id ?? '',
          select,
          failure,
          construct
        ),
    });
  function select(ref: string) {
    if (ref !== point.ref || !controller.current) return;
    controller.current.select(ref);
    const header = document.createElement('div');
    header.className = 'lia-place-details__native-title';
    setPopup({
      ref,
      label: data.label,
      element: document.createElement('div'),
      header,
      invoker: choice.current,
    });
  }
  const dismiss = useCallback(() => {
    setPopup(null);
  }, []);
  return (
    <div ref={sentinel} className="lia-route-map__content lia-location-map__content">
      {popup && state === 'ready' && (
        <MapDetailsPopup popup={popup} controller={controller} onDismiss={dismiss}>
          <section className="lia-place-details" aria-label={data.label}>
            {data.address && <p className="lia-place-details__address">{data.address}</p>}
            <p>
              {data.position.lat.toFixed(6)}, {data.position.lng.toFixed(6)}
            </p>
            <div className="lia-place-details__links">
              <a href={point.url} target="_blank" rel="noopener noreferrer">
                <ExternalLink size={14} aria-hidden="true" />
                {t('chat.position_map.maps')}
              </a>
            </div>
          </section>
        </MapDetailsPopup>
      )}
      <div
        className="lia-route-map__stage"
        data-map-shown={state === 'loading' || state === 'ready'}
      >
        <div
          ref={element}
          className="lia-route-map__canvas"
          role="region"
          aria-label={t('chat.location_map.map')}
          aria-hidden={state !== 'ready'}
          data-active={state === 'ready'}
        />
        {state !== 'ready' && children}
      </div>
      {cost && (
        <div className="lia-route-map__toolbar">
          <PaidMapOffer
            state={state}
            explicit={explicit}
            label={t('chat.location_map.activate')}
            onActivate={activate}
          />
          <span className="lia-route-map__cost">{t('chat.route_map.cost', { cost })}</span>
        </div>
      )}
      {state === 'ready' && (
        <div
          className="lia-route-map__choices"
          role="group"
          aria-label={t('chat.location_map.details')}
        >
          <button ref={choice} type="button" onClick={() => select(point.ref)}>
            {data.label}
          </button>
          <button
            type="button"
            aria-label={t('chat.position_map.recenter')}
            onClick={() => controller.current?.fit()}
          >
            <LocateFixed aria-hidden="true" size={18} />
          </button>
        </div>
      )}
      {state === 'error' && (
        <p role="alert" className="lia-route-map__notice">
          {t('chat.route_map.error')}
        </p>
      )}
      {reportFailed && <MapReportFailure onRetry={retryReport} />}
    </div>
  );
}

/**
 * Application surfaces for the film, drawn after the product's current
 * screens (`apps/web/public/screenshots`, captured 2026-11-10 with fictional
 * data) at 1.6x the application's own scale so they stay readable inside a
 * landing frame. Labels are the French interface strings
 * (`apps/web/locales/fr/translation.json`): « Mon dashboard », « Brouillon à
 * valider », « Confirmer », « Modifier », « Annuler », « Écris ton
 * message... ». Chrome glyphs are Lucide, card glyphs filled Material
 * Symbols, as in the product. Nothing here mounts an account or a transport.
 */
import React, { type CSSProperties, type ReactNode } from 'react';
import {
  Bell,
  Brain,
  CircleHelp,
  ClipboardList,
  Clapperboard,
  CloudSun,
  Coins,
  Globe,
  LayoutDashboard,
  LibraryBig,
  LogOut,
  Map,
  Menu,
  MessageSquare,
  MessageSquareText,
  Moon,
  Network,
  PenLine,
  Radio,
  Scale,
  Settings,
  SquareKanban,
  Users,
  VolumeX,
  Wrench,
} from 'lucide-react';
import { clamp } from '../motion';

export function FrFlag({ size = 34 }: { size?: number }) {
  return (
    <div style={{ display: 'flex', width: size, height: size * 0.7, borderRadius: 3, overflow: 'hidden', boxShadow: '0 0 0 1px rgba(0,0,0,0.12)' }}>
      <div style={{ flex: 1, background: '#1d4ed8' }} />
      <div style={{ flex: 1, background: '#ffffff' }} />
      <div style={{ flex: 1, background: '#dc2626' }} />
    </div>
  );
}

/**
 * The header's destinations in the product's order (`apps/web/src/lib/dashboard-nav.ts`,
 * v6.0.0): the dashboard, the chat, the Tools, the SMS, Relations, the meetings, the board,
 * the spaces, Writing, the weather, the World, Media, personal growth, the alerts, the
 * settings and the help.
 */
const NAV_ICON = { size: 24, strokeWidth: 2.2 } as const;
const NAV: Array<{ key: string; icon: ReactNode }> = [
  { key: 'dashboard', icon: <LayoutDashboard {...NAV_ICON} color="#10a36d" /> },
  { key: 'chat', icon: <MessageSquare {...NAV_ICON} color="#2f80c4" /> },
  { key: 'tools', icon: <Wrench {...NAV_ICON} color="#2f80c4" /> },
  { key: 'sms', icon: <MessageSquareText {...NAV_ICON} color="#3b7dd8" /> },
  { key: 'relations', icon: <Users {...NAV_ICON} color="#8b5cf6" /> },
  { key: 'meetings', icon: <ClipboardList {...NAV_ICON} color="#3b7dd8" /> },
  { key: 'workboard', icon: <SquareKanban {...NAV_ICON} color="#3b7dd8" /> },
  { key: 'spaces', icon: <LibraryBig {...NAV_ICON} color="#2b8fb0" /> },
  { key: 'writing', icon: <PenLine {...NAV_ICON} color="#e0782b" /> },
  { key: 'weather', icon: <CloudSun {...NAV_ICON} color="#e6a817" /> },
  { key: 'world', icon: <Map {...NAV_ICON} color="#3aa17e" /> },
  { key: 'media', icon: <Clapperboard {...NAV_ICON} color="#7c5cd6" /> },
  { key: 'growth', icon: <Brain {...NAV_ICON} color="#c0569a" /> },
  { key: 'alerts', icon: <Bell {...NAV_ICON} color="#e69a17" /> },
  { key: 'settings', icon: <Settings {...NAV_ICON} color="#7d6fb3" /> },
  { key: 'help', icon: <CircleHelp {...NAV_ICON} color="#5b6bd6" /> },
];

const BAR_END: ReactNode[] = [
  <Network key="n" size={26} color="#3f8f6e" strokeWidth={2.1} />,
  <Globe key="g" size={26} color="#273a6b" strokeWidth={2.1} />,
  <Radio key="r" size={26} color="#4b5a73" strokeWidth={2.1} />,
  <VolumeX key="v" size={26} color="#4b5a73" strokeWidth={2.1} />,
  <div key="c" style={{ padding: 6, borderRadius: 11, border: '1.5px solid rgba(0,97,155,0.35)', background: 'rgba(0,97,155,0.08)', display: 'flex' }}>
    <Coins size={24} color="#00619b" strokeWidth={2.1} />
  </div>,
  <Moon key="m" size={26} color="#d39b14" strokeWidth={2.1} />,
  <Scale key="s" size={26} color="#6b7480" strokeWidth={2.1} />,
];

/**
 * The application header. `endIcons` keeps the first N controls of the right
 * cluster, the way the product drops them on narrower windows.
 */
export function AppBar({ active, endIcons = BAR_END.length }: { active?: string; endIcons?: number }) {
  return (
    <div className="app-bar">
      <div className="lia-badge">LIA</div>
      <div className="nav-icons">
        {NAV.map((n) => (
          <div key={n.key} className={`nav-ic ${n.key === active ? 'on' : ''}`}>
            {n.icon}
          </div>
        ))}
      </div>
      <div className="bar-end">
        {BAR_END.slice(BAR_END.length - endIcons)}
        <FrFlag />
        <div className="logout">
          <LogOut size={24} strokeWidth={2.2} />
        </div>
      </div>
    </div>
  );
}

/** The application window as a floating panel on the cosmos. */
export function AppWindow({
  width,
  height,
  active,
  endIcons = 2,
  children,
  style,
}: {
  width: number;
  height: number;
  active?: string;
  endIcons?: number;
  children: ReactNode;
  style?: CSSProperties;
}) {
  return (
    <div className="app" style={{ width, height, ...style }}>
      <div className="app-glow" />
      <AppBar active={active} endIcons={endIcons} />
      <div style={{ position: 'absolute', left: 0, top: 84, width, height: height - 84 }}>{children}</div>
    </div>
  );
}

export function Card({ style, children, className = '' }: { style?: CSSProperties; children: ReactNode; className?: string }) {
  return (
    <div className={`card ${className}`} style={{ position: 'absolute', ...style }}>
      {children}
    </div>
  );
}

export function Toggle({ on }: { on: number }) {
  const t = clamp(on);
  return (
    <div className="toggle" style={{ background: `rgb(${Math.round(207 - 207 * t)},${Math.round(211 - 114 * t)},${Math.round(218 - 63 * t)})` }}>
      <i style={{ transform: `translateX(${t * 32}px)` }} />
    </div>
  );
}

/** Pointer arrow with an optional click ripple (`press` 0..1). */
export function Cursor({ x, y, press = 0, ripple = 0 }: { x: number; y: number; press?: number; ripple?: number }) {
  return (
    <>
      {ripple > 0 && ripple < 1 && (
        <div
          className="ripple"
          style={{
            left: x - 50 * ripple - 4,
            top: y - 50 * ripple - 4,
            width: 100 * ripple + 8,
            height: 100 * ripple + 8,
            border: `3px solid rgba(0,97,155,${0.7 * (1 - ripple)})`,
            background: `rgba(0,97,155,${0.14 * (1 - ripple)})`,
          }}
        />
      )}
      <div className="cursor" style={{ left: x - 6, top: y - 5, transform: `scale(${1 - press * 0.16})` }}>
        <svg width="46" height="58" viewBox="0 0 42 53">
          <path d="M5 3 5 39 15 30 23 47 30 43 22 27 36 27Z" fill="#fff" stroke="#14233d" strokeWidth="3" strokeLinejoin="round" />
        </svg>
      </div>
    </>
  );
}

/** A finger tap on a touch screen: a soft disc that expands and fades. */
export function Tap({ x, y, t }: { x: number; y: number; t: number }) {
  if (t <= 0 || t >= 1) return null;
  const r = 26 + 70 * t;
  return (
    <div
      className="ripple"
      style={{
        left: x - r,
        top: y - r,
        width: r * 2,
        height: r * 2,
        background: `radial-gradient(circle, rgba(255,255,255,${0.55 * (1 - t)}) 0%, rgba(0,97,155,${0.25 * (1 - t)}) 60%, transparent 72%)`,
        border: `2px solid rgba(255,255,255,${0.6 * (1 - t)})`,
      }}
    />
  );
}

/** Generic phone (no vendor styling): frame, island, status bar, screen. */
export function Phone({
  width = 440,
  height = 920,
  time = '7:02',
  children,
  style,
}: {
  width?: number;
  height?: number;
  time?: string;
  children: ReactNode;
  style?: CSSProperties;
}) {
  return (
    <div className="phone" style={{ width, height, ...style }}>
      <div className="phone-screen">
        <div className="app-glow" />
        <div className="phone-island" />
        <div className="status-bar">
          <span>{time}</span>
          <span style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <SignalGlyph />
            <span style={{ fontSize: 18 }}>5G</span>
            <BatteryGlyph />
          </span>
        </div>
        {children}
      </div>
    </div>
  );
}

function SignalGlyph() {
  return (
    <svg width="26" height="18" viewBox="0 0 26 18">
      {[0, 1, 2, 3].map((i) => (
        <rect key={i} x={i * 6.5} y={14 - i * 4} width="4.5" height={4 + i * 4} rx="1.2" fill="#1f2937" />
      ))}
    </svg>
  );
}

function BatteryGlyph() {
  return (
    <svg width="38" height="18" viewBox="0 0 38 18">
      <rect x="1" y="1" width="32" height="16" rx="4.5" fill="none" stroke="#1f2937" strokeWidth="1.6" opacity="0.6" />
      <rect x="3.5" y="3.5" width="24" height="11" rx="2.6" fill="#1f2937" />
      <rect x="34.5" y="6" width="2.5" height="6" rx="1.2" fill="#1f2937" opacity="0.6" />
    </svg>
  );
}

/** The mobile header of the application (badge + menu, icons, flag, logout). */
export function MobileBar() {
  return (
    <div style={{ display: 'flex', alignItems: 'center', gap: 26, padding: '6px 26px 14px', borderBottom: '1px solid #e3dfd7', background: 'rgba(241,238,233,0.9)' }}>
      <div className="lia-badge" style={{ width: 84, height: 56, fontSize: 21, gap: 4 }}>
        LIA
        <Menu size={20} strokeWidth={2.4} />
      </div>
      <Network size={26} color="#3f8f6e" strokeWidth={2.1} />
      <VolumeX size={26} color="#4b5a73" strokeWidth={2.1} />
      <Moon size={26} color="#d39b14" strokeWidth={2.1} />
      <div style={{ marginLeft: 'auto', display: 'flex', alignItems: 'center', gap: 18 }}>
        <FrFlag size={36} />
        <div className="logout" style={{ width: 52, height: 52 }}>
          <LogOut size={24} strokeWidth={2.2} />
        </div>
      </div>
    </div>
  );
}

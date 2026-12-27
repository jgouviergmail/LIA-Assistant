/**
 * What a beginner types in the guide's search, by the chapter they should land on first.
 *
 * Their words, seldom the guide's: `src/data/user-guide/search.json` leads from the ones
 * to the others. A search somebody misses in real life enters here with its chapter, then
 * the index is completed until `search.guard.test.ts` finds it.
 */

import type { Language } from '@/i18n/settings';

import type { GuideChapterId } from '../chapters';

export const BEGINNER_QUERIES: Readonly<
  Record<GuideChapterId, Readonly<Record<Language, readonly string[]>>>
> = {
  chat: {
    fr: ['poser une question', 'nouvelle conversation'],
    en: ['ask a question', 'new chat'],
    de: ['eine Frage stellen', 'neues Gespräch'],
    es: ['hacer una pregunta', 'nueva conversación'],
    it: ['fare una domanda', 'nuova conversazione'],
    zh: ['怎么提问', '新对话'],
  },
  day: {
    fr: ['tableau de bord'],
    en: ['dashboard'],
    de: ['Übersicht'],
    es: ['panel'],
    it: ['dashboard'],
    zh: ['仪表盘'],
  },
  mail: {
    fr: [
      'e-mail',
      'gmail',
      'répondre à un mail',
      'envoyer un mail',
      'pièce jointe',
      'synchroniser',
    ],
    en: ['mails', 'gmail', 'reply to an email', 'send an email', 'attachment', 'connect'],
    de: ['E-Mail', 'Gmail', 'auf eine Mail antworten', 'eine Mail senden', 'synchronisieren'],
    es: ['email', 'gmail', 'responder a un correo', 'enviar un correo', 'conectar'],
    it: ['email', 'gmail', 'rispondere a una mail', 'inviare una mail', 'sincronizzare'],
    zh: ['电子邮件', 'gmail', '回复邮件', '发邮件', '同步'],
  },
  planning: {
    fr: [
      'calendrier',
      'rdv',
      'liste de courses',
      'comment annuler un rappel',
      'emploi du temps',
      'temps libre',
      'to do',
    ],
    en: ['calendar', 'shopping list', 'cancel a reminder', 'free time', 'to do list'],
    de: ['Kalender', 'Termin', 'Einkaufsliste', 'freie Zeit', 'To-do-Liste'],
    es: ['calendario', 'cita', 'lista de la compra', 'tiempo libre', 'lista de tareas'],
    it: ['calendario', 'appuntamento', 'lista della spesa', 'tempo libero', 'lista'],
    zh: ['日历', '购物清单', '取消提醒', '空闲时间', '待办清单'],
  },
  people: {
    fr: ['mes contacts'],
    en: ['my contacts'],
    de: ['Kontakte'],
    es: ['mis contactos'],
    it: ['i miei contatti'],
    zh: ['联系人'],
  },
  outside: {
    fr: [
      'internet',
      'il va pleuvoir ?',
      'programme télé',
      'itinéraire',
      'chercher sur le web',
      'quel temps fait-il',
      'voiture',
    ],
    en: ['internet', 'will it rain', 'tv', 'directions', 'search the web', 'car'],
    de: ['Internet', 'Regen', 'Fernsehprogramm', 'Route', 'im Web suchen', 'Auto'],
    es: ['internet', 'va a llover', 'programa de la tele', 'ruta', 'buscar en la web', 'coche'],
    it: [
      'internet',
      'pioggia',
      'programmi tv',
      'percorso',
      'cercare sul web',
      'che tempo fa',
      'auto',
    ],
    zh: ['互联网', '会下雨吗', '电视节目', '导航', '搜索网页', '开车'],
  },
  documents: {
    fr: ['lire un pdf', 'factures', 'importer un fichier'],
    en: ['read a pdf', 'invoices', 'upload'],
    de: ['PDF lesen', 'Rechnungen', 'hochladen', 'Ordner'],
    es: ['leer un pdf', 'facturas', 'subir un archivo'],
    it: ['leggere un pdf', 'bollette', 'caricare un file', 'cartella'],
    zh: ['阅读PDF', '发票', '上传文件', '错误'],
  },
  create: {
    fr: ['traduire un texte', 'faire une image', 'powerpoint', 'reformuler'],
    en: ['translate a text', 'make a picture', 'powerpoint', 'rephrase'],
    de: ['Text übersetzen', 'ein Bild erstellen', 'PowerPoint', 'umformulieren'],
    es: ['traducir un texto', 'crear una imagen', 'powerpoint', 'reescribir'],
    it: ['tradurre un testo', 'creare un immagine', 'powerpoint', 'riformulare'],
    zh: ['翻译', '生成图片', 'ppt', '改写'],
  },
  meetings: {
    fr: ['enregistrer une réunion', 'compte rendu'],
    en: ['record a meeting'],
    de: ['Besprechung aufnehmen'],
    es: ['grabar una reunión'],
    it: ['registrare una riunione', 'nota'],
    zh: ['会议录音'],
  },
  workboard: {
    fr: ['gestion de projet', 'signaler un bug', 'support'],
    en: ['project', 'report a bug', 'support'],
    de: ['Projekt', 'Fehler melden', 'Support'],
    es: ['proyecto', 'informar de un error', 'soporte'],
    it: ['progetto', 'segnalare un errore', 'assistenza'],
    zh: ['项目', '报告问题', '反馈'],
  },
  practice: {
    fr: ["apprendre l'anglais", 'minuteur', 'compteur de pas'],
    en: ['learn english', 'timer', 'step counter'],
    de: ['Englisch lernen', 'Timer', 'Schrittzähler'],
    es: ['aprender inglés', 'temporizador', 'contar mis pasos'],
    it: ['imparare inglese', 'timer', 'contapassi'],
    zh: ['学英语', '计时器', '步数'],
  },
  voice: {
    fr: ['dicter', 'microphone', 'caméra', 'lire à voix haute'],
    en: ['dictation', 'microphone', 'camera', 'read aloud'],
    de: ['diktieren', 'Mikrofon', 'Kamera', 'vorlesen'],
    es: ['dictar', 'micrófono', 'cámara', 'voz alta'],
    it: ['dettare', 'microfono', 'fotocamera', 'ad alta voce'],
    zh: ['口述', '麦克风', '摄像头', '朗读'],
  },
  proactive: {
    fr: ['notifications', 'ne pas déranger'],
    en: ['notifications', 'do not disturb'],
    de: ['Benachrichtigungen', 'nicht stören'],
    es: ['notificaciones', 'no molestar'],
    it: ['notifiche', 'non disturbare'],
    zh: ['通知', '免打扰'],
  },
  routines: {
    fr: ['tous les matins', 'automatique'],
    en: ['every morning', 'automatic'],
    de: ['jeden Morgen', 'automatisch'],
    es: ['todas las mañanas', 'automático'],
    it: ['ogni mattina', 'automatico'],
    zh: ['每天早上', '自动化'],
  },
  devices: {
    fr: ['whatsapp', "installer l'application", 'téléphoner', 'iPhone'],
    en: ['whatsapp', 'install the app', 'phone calls', 'Android'],
    de: ['WhatsApp', 'App installieren', 'telefonieren', 'iPhone'],
    es: ['whatsapp', 'instalar la aplicación', 'llamar por teléfono', 'móvil'],
    it: ['whatsapp', "installare l'app", 'telefonare', 'cellulare'],
    zh: ['微信', '安装应用', '打电话', '安卓'],
  },
  together: {
    fr: ['ma famille'],
    en: ['my family'],
    de: ['meine Familie'],
    es: ['mi familia'],
    it: ['la mia famiglia'],
    zh: ['我的家人'],
  },
  extend: {
    fr: ['plugins'],
    en: ['plugins'],
    de: ['Plugins'],
    es: ['plugins'],
    it: ['plugin'],
    zh: ['插件'],
  },
  look: {
    fr: [
      'agrandir le texte',
      'mode sombre',
      'changer la langue',
      'paramètres',
      'masquer le compagnon',
    ],
    en: [
      'bigger text',
      'dark mode',
      'change the language',
      'preferences',
      'change language',
      'hide the companion',
    ],
    de: ['Schrift größer', 'dunkler Modus', 'Sprache ändern', 'Optionen', 'Begleiter ausblenden'],
    es: [
      'agrandar el texto',
      'modo oscuro',
      'cambiar el idioma',
      'configuración',
      'ocultar el compañero',
    ],
    it: [
      'ingrandire il testo',
      'modalità scura',
      'cambiare lingua',
      'opzioni',
      'nascondere il compagno',
    ],
    zh: ['放大文字', '深色模式', '更改界面语言', '选项', '更改语言', '隐藏伙伴'],
  },
  memory: {
    fr: ['souvenirs', 'oublier', 'historique'],
    en: ['memories', 'forget', 'history'],
    de: ['Gedächtnis', 'vergessen', 'Verlauf'],
    es: ['recuerdos', 'olvidar', 'historial'],
    it: ['ricordi', 'dimenticare', 'cronologia'],
    zh: ['记忆', '忘记', '历史记录'],
  },
  trust: {
    fr: [
      "c'est gratuit ?",
      'combien ça coûte',
      'vie privée',
      'supprimer mon compte',
      'mot de passe',
      'double authentification',
      'se déconnecter',
    ],
    en: [
      'is it free?',
      'how much does it cost',
      'privacy',
      'delete my account',
      'password',
      'export my data',
      'sign out',
    ],
    de: ['ist das kostenlos?', 'Preis', 'Datenschutz', 'Konto löschen', 'Passwort', 'abmelden'],
    es: [
      '¿es gratis?',
      'precio',
      'privacidad',
      'eliminar mi cuenta',
      'contraseña',
      'cerrar sesión',
    ],
    it: [
      'è gratis?',
      'prezzo',
      'privacy',
      'eliminare il mio account',
      'password',
      'disconnettersi',
    ],
    zh: ['免费吗', '价格', '隐私', '删除账户', '密码', '退出登录'],
  },
};

/** What the guide has nothing to say about. */
export const UNANSWERED_QUERIES: Readonly<Record<Language, readonly string[]>> = {
  fr: ['recette', 'vol pour Lisbonne'],
  en: ['recipe', 'flight to Lisbon'],
  de: ['Rezept', 'Flug nach Lissabon'],
  es: ['receta', 'vuelo a Lisboa'],
  it: ['ricetta', 'volo per Lisbona'],
  zh: ['菜谱', '机票'],
};

/** Questions that name nothing to look for: the home already answers them. */
export const EMPTY_QUERIES: Readonly<Record<Language, readonly string[]>> = {
  fr: ['comment ça marche', 'aide'],
  en: ['how does it work', 'help'],
  de: ['wie funktioniert das', 'Hilfe'],
  es: ['cómo funciona', 'ayuda'],
  it: ['come funziona', 'aiuto'],
  zh: ['怎么用', '帮助'],
};

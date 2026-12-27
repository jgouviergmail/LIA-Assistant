# External access (Siri, Android, ESP32, a server)

## What is external access?

Your own devices can talk to LIA in plain text: an iPhone Shortcut you start with Siri, an Android
automation app, an ESP32 with a button and a screen, or the server of your website. A device sends
your message as text; LIA answers in text, as if you had typed it in the app. If you want the answer
read aloud, your device does it.

It is off until you turn it on in **Settings › External access**, and your instance's administrator
can switch it off for everyone. The integration guide, in the same place, gives the Siri, Android,
ESP32 and server recipes with your instance's address written in.

## How do I connect a device?

1. Turn on **Allow my devices to talk to LIA**.
2. Make a key for the device: its name, its level, and whether its answers are concise. You are
   asked to confirm your identity first. The key is shown **once**: copy it into the device.
3. Follow the guide for your device: the address, the key in the `Authorization` header, the
   message as plain text.

Revoke a key in one click if the device is lost; its next call is refused at once. **New secret**
gives the same key a new secret and stops the old one.

## What can a key do?

- **Read only**: LIA asks and reads; it takes no action.
- **Standard**: LIA acts as in the app. Anything that needs your confirmation (sending a mail,
  creating an event…) waits for you **in LIA**, never on the device, and the answer gives you the
  link.
- **Complete**: LIA no longer asks before the acts you may dispense (writing a mail, an SMS, a call,
  creating an event, a task, a contact, a routine or a reminder, signing in to a site with your
  vault). A deletion, a site's form, a
  connected tool, a network access and the browser still wait in LIA. Choosing Complete shows you
  this list first. Your register shows each act a Complete key dispensed. If your administrator
  switched permissions without asking off, a Complete key asks as a Standard one does.

Give a Complete key only to a device you alone use: whoever holds it can act in your name.

## Where do the messages go?

To your Main discussion, or to the discussion the device names, or to a new one it creates. Each
message is yours: it appears in that discussion like a typed one, and LIA remembers and learns from
it the same way.

## What are concise answers?

An option per key: the answer states every fact you asked for (times, dates, names, amounts) and
nothing more, with no greeting and no recap. An action is said in one line too: what waits for your
confirmation in LIA (« To confirm in LIA: Email to … »), or what was done (« Done: Email to … »).
It suits a voice or a small screen.

## What if the answer takes long?

A device waits for the answer for the time it asks (`wait`). If LIA needs longer, the answer says it
is still working: ask for the rest a moment later. An iPhone Shortcut asks for its latest request;
other devices can use the request's handle. A clarification LIA asks (« Which Paul? ») is answered
by your next message from the device.

## Does it cost anything?

A message costs what the same message typed in the app costs, and counts toward the same limits.
Asking where a request stands costs nothing.

## Is external access secure?

• a key is shown once; LIA keeps only a fingerprint of it, never the key itself
• **Revoke** stops a key at once, **New secret** replaces it on the same device
• each key has its own request limits, and your usage limits apply as in the app
• never put a key in a web page or in a program that relays other people's text
• the messages a device sends are yours: they appear in the discussion they name, like typed ones

## Can a device talk with LIA out loud?

Yes, with **Settings › External access (Audio Direct)**, if your instance offers it. A device of
yours, such as the LIA companion, then holds a real spoken conversation with LIA, like the app's
direct live session: it uses your Live connector, looks up your calendar, mail or notes while it
talks to you, and never acts on its own; when the conversation ends, what you said becomes your own
message in the discussion. The section only makes the device's key (shown once, after confirming
your identity), gives it a new secret or revokes it: it has no level and no option. Anyone who
speaks to the device while it listens speaks as you, so revoke the key if the device is lost or
given away. This key works for the voice only; an API key cannot open a voice session, nor an
Audio Direct key send a text message.

## What is the LIA companion, and how do I get one?

A small connected medallion that is LIA's face and voice: a **Waveshare ESP32-S3-Touch-AMOLED-1.8** or
**ESP32-S3-Touch-AMOLED-1.75C** board (round screen), one firmware for both, with two living white eyes
on black and a button that opens a spoken conversation.

• **What it does**: the BOOT button, or a double tap on the screen, opens your Live direct session on
  the provider and model chosen in LIA, and closes it; a finger on the eyes cuts the voice short, its
  status card (the PWR button) sets the volume and the microphone, and the session's duration and
  cost show beside the green dot
• **When the Wi-Fi is too weak for a conversation**: the red dot at the top blinks and nothing
  opens, the screen says "Weak Wi-Fi"; bring it closer to your router
• **Its eyes** have a mood that kindness warms and roughness sours; they fall asleep at night and
  wake when the device is shaken or picked up
• **Building it**: its free firmware is in LIA's repository, in `devices/companion`; you write your
  Wi-Fi, your server's address and the key made in **Settings › External access (Audio Direct)**
  into it, then build and flash it by following the companion guide
• it runs on USB power or on a small battery plugged into it, which it charges itself; PWR held
  turns it off, held again turns it on; it keeps nothing of what is said, only its settings, its
  own readings (battery, last voice used) and the id of a session in progress

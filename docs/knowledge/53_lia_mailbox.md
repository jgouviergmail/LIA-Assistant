# LIA's own mailbox — writing to LIA by e-mail

Write to LIA from your mail client: LIA answers by e-mail and writes to you from its own address.

## How do I give LIA a mailbox of its own?

LIA can have a mailbox all to itself: a Gmail account you create for LIA and connect once.
• **Create the account** at Google, like any Gmail address
• in **Settings › Connectors**, open **LIA's own mailbox** and click **Connect LIA's mailbox**
• in Google's window, choose **that account**, never your own

LIA refuses the connection, and says why, when your LIA account's address is not verified, when the
account you chose is yours or the one behind one of your services, or when another LIA instance
already uses that mailbox. If the mailbox already holds e-mails, LIA asks you to confirm: nothing
that was there before the connection is read or moved.

**Avoid this:** Do not add that address to your own Gmail's “Send mail as” identities with “Treat as
an alias” ticked: your replies would come back to you instead of reaching LIA.

## What can I do by writing to LIA?

Everything you do in the discussion. Write to LIA's address **from your account's address**: your
e-mail becomes a message of your main discussion, LIA answers it **by e-mail within a few minutes**,
and the exchange shows in the chat too.
• **The subject and the text** are your request; to go on, simply reply to LIA's e-mail
• **Your attachments** are read like a file dropped in the chat, within the same limits; a picture
  pasted into the text of the e-mail is not read
• **The files LIA makes** come attached to its answer
• **A forward** is your message: what you forward is read as somebody else's text

An e-mail too long for a chat message is refused, and LIA tells you so by e-mail, with the limit.

## Whose e-mails does LIA answer, and what happens to the others?

LIA answers **you** only: e-mails sent from your account's verified address, and only when the mail
service that delivered them proves they really come from it. A sender's name is not enough: anybody
can write one.

Everything else — advertising, strangers, automatic replies, e-mails pretending to be you — **goes
to the mailbox's trash unread**, and LIA never answers it. The mailbox's card shows three counts:
**Received**, **Answered**, **Set aside**.

If one of your e-mails stays unanswered, look at those counts: an e-mail you send through another
service than the one of your address may not be provable, and the card tells you so.

## Who does LIA write to from that mailbox?

**You, and nobody else.** From that mailbox LIA writes to your account's verified address only:
there is no way to make it write anywhere else, in the chat or by e-mail. LIA uses it to:
• **answer you** when you write to it
• **ask you a question** when an action needs your approval
• **send you what you ask for** (“send me that by e-mail”)
• **notify you**, if you chose to receive some notifications by e-mail

To write to anyone else, LIA goes through **your** mailbox, with your confirmation, as before.

## How do I confirm an action by e-mail?

When your request needs your approval — sending an e-mail to someone, creating an event — LIA sends
you **its question by e-mail**, with what it is about to do. **Reply to that very e-mail**: yes, no,
or a change, in your own words.
• only a reply **to the question's e-mail** answers it; a new e-mail sent while a question waits
  starts nothing, and LIA reminds you that a question is waiting
• you can also answer it **in the chat**: once settled there, your reply by e-mail becomes an
  ordinary message
• the question **waits for a limited time**, stated in its e-mail: after that, nothing is done, and
  your reply becomes an ordinary message

## Can I receive my notifications by e-mail?

Yes, once LIA's mailbox is connected. In **Settings › Notifications › By event**, an **Email**
column appears beside Push, Toast and Banner: it is **off at first** for every kind of message, and
you switch on the ones you want to receive that way.

The e-mail leaves LIA's mailbox for your account's address. If you reply to it, your reply is a
message to LIA, read under the notification. You can also ask LIA for this setting in the chat. The
column goes away when the mailbox is disconnected or the feature switched off.

## What is the line about tokens and cost at the end of an e-mail?

An e-mail of LIA's that a model run produced ends with what it consumed: **tokens in, tokens out,
cost** — the figures of the chat bubble. No exact figure, no line: a notice no model worked on
carries none.

Two wordings exist:
• **“used”**: the account is closed, that is the total
• **“when this was sent”**: the e-mail left while LIA was still working (a question, or an e-mail
  you asked for along the way); the total, shown in the application, may be higher

## LIA did not answer my e-mail: why?

The possible causes:
• you wrote **from another address** than your account's, or through a service that cannot prove the
  sender: the e-mail is set aside (the card's **Set aside** count)
• **a question is waiting for your answer**: reply to its e-mail first
• you reached the **number of e-mails handled per hour**: LIA tells you once, and your e-mails wait
• your account was **busy with another request**: the e-mail waits for the next pass
• the mailbox is waiting for a **reconnection** (the card says so), or the feature is switched off
  on your instance

LIA checks the mailbox every few minutes: an answer is never instant. If its work failed or was
interrupted, LIA writes so in the thread, and never runs again a request whose outcome it does not
know.

## What happens when I disconnect the mailbox?

LIA no longer reads it or writes from it; the Email column of the notifications goes away.
• **the record** of what arrived and of what LIA sent is erased: the counts start again from zero at
  the next connection
• **the e-mails themselves** stay in the Gmail mailbox, and **your discussion** keeps what was said
• LIA removes from the mailbox the label that reserved it for this instance; if Google could not be
  reached at that moment, delete the “lia-instance/…” label in that Gmail yourself before connecting
  it elsewhere

A mailbox serves **one LIA instance at a time**.

## Does the administrator need to enable LIA's mailbox?

Yes. The feature is **off by default**: the administrator allows it in the instance's configuration
(**LIA_MAILBOX_ENABLED**), then can switch it off or back on at any time in **Settings ›
Administration › Platform capabilities**. It reuses the Google application already configured for
the connectors: no return address to add.

While it is off, nothing is read or sent; the connected mailboxes and their record are kept, and you
can still disconnect yours.

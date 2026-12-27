# Email, Calendar & Contacts Examples

## How do I search my contacts?
**Google Contacts** - Talk naturally to LIA:

**🔍 Simple search:**
• "*Find John's contact*"
• "*Show me Mary Smith's phone number*"
• "*What's Peter's email?*"

**🔍 Advanced search:**
• "*Find all contacts at Acme Corp*"
• "*Search for contacts with a number starting with 555*"
• "*List my contacts in New York*"

**📋 Results display:**
LIA displays a card for each contact with name, photo, phones, emails and organization. Photos are clickable and display larger (2x zoom) in a modal window.

**💡 Tip:**
You can then say "*the first one*" or "*the one from company X*" to reference a contact.

## How do I modify or delete an event?
**Google Calendar** - Modification and deletion:

**✏️ Modify an event:**
• "*Move my 3pm meeting to 4pm*"
• "*Change tomorrow's meeting location to room B*"
• "*Add Mary as a participant to Monday's meeting*"
• "*Extend the meeting by one hour*"

**🗑️ Delete an event:**
• "*Cancel tomorrow's meeting*"
• "*Delete the appointment with Dr. Martin*"
• "*Cancel all my events on Friday*"

**⚠️ Approval required:**
Any modification or deletion requires your explicit confirmation.

**📧 Notifications:**
If the event has participants, they will be automatically notified of changes by Google Calendar.

## How do I search my drive files?
**Google Drive or OneDrive** - Exploring your files:

**🔍 Search by name:**
• "*Find the budget file*"
• "*Search for the Q3 report document*"
• "*Where is the meeting notes file?*"

**🔍 Search by type:**
• "*Show my PDF files*"
• "*List spreadsheets in my Drive*"
• "*Find presentations*"

**🔍 Search by date/sharing:**
• "*Files modified this week*"
• "*Documents shared by Mary*"
• "*My recent files*"

**📋 Results:**
LIA displays the name, type, size and modification date of each file, with a link to open it in your drive.

**💡 Then:**
Say "*open the first one*" or "*read the report content*" to access the file.

## How do I read a file of my drive?
**Google Drive or OneDrive** - Reading content:

**📖 Read a document:**
• "*Open the Q3 report document*"
• "*Show me the content of the notes file*"
• "*Read the first file*"

**📊 Supported file types:**
• 📄 Text documents (Google Docs, .txt, .docx)
• 📊 Spreadsheets (Google Sheets, .xlsx) - structure preserved
• 📽️ Presentations (Google Slides, .pptx) - slide text
• 📝 Plain text files

**⚠️ Limitations:**
• Images and graphics are not displayed (text only)
• Very large files may be truncated
• Binary files (videos, zip) are not readable

**💡 Tip:**
For complex files, ask for a summary: "*Summarize the report content*"

## How do I write into a spreadsheet or a document?
**Google Sheets / Docs, Word and Excel on OneDrive** - Writing, always confirmed:

**✍️ What you can ask:**
• "*Add the line Rent / 1200 to my budget sheet*"
• "*Put 1300 in B2 of the Expenses tab*"
• "*Append this note at the end of the meeting doc*"

**🛡️ Nothing is written before you approve:**
The preview shows the EXACT rows or text that will land in the file — you read
what you are approving, then confirm or cancel. No new permission is requested:
the access to your drive you already granted is enough.

**📐 Bounds:**
• Rows are added below the existing table, or a range is overwritten if you name one
• A chat-driven write is a correction or a small addition (up to 50 rows), not a bulk import
• On OneDrive, text is added to a Word file; an Excel workbook can be written on a work account only, and is refused before any card on a personal one

## How do I manage my tasks?
**Google Tasks / Microsoft To Do** - Task management:

**📋 View tasks:**
• "*Show my tasks*"
• "*What do I have to do?*"
• "*List my current tasks*"

**➕ Create a task:**
• "*Add a task: call the bank*"
• "*Create a task 'Prepare the presentation' for Friday*"
• "*Remind me to send the report tomorrow*"

**✅ Complete a task:**
• "*Mark the 'call the bank' task as done*"
• "*I finished the first task*"

**📝 Task lists:**
• "*Show my task lists*"
• "*Tasks from the Projects list*"
• "*Create a task in the Shopping list*"

**💡 Tip:**
"*Show my tasks*" reads **all your lists** and says which list each task is in; name a list to see only that one. Your **default list**, set on your tasks connector, does one thing only: it is where a new task goes when you name no list — the confirmation card says which. Commands are the same regardless of whether you use Google Tasks or Microsoft To Do — LIA automatically uses the active provider.

## What is the draft and approval system?
To protect your data, anything that reaches someone else or cannot be undone in one gesture goes through a **draft system**:

**🔒 How it works:**
1. You request an action ("*Send an email to John*")
2. LIA prepares a **draft**
3. You see a **card** with every field (recipient, subject, body…)
4. Three options:
   • ✅ **Approve**: the action is executed
   • ✏️ **Edit**: correct the draft, when its content can be changed (an e-mail, an event, a contact, a task, a file share, an SMS, a routine, an auto-reply, a mail filter, the text or the rows written to a document, a call's objective); a deletion or a web form is confirmed or cancelled as it stands. When LIA cannot apply your change, it says so and keeps the card
   • ❌ **Cancel**: nothing is done

**📋 Actions concerned:**
• Sending, replying, forwarding emails
• Creating, modifying, deleting events
• Creating, modifying contacts
• Creating tasks
• Deleting emails
• Answering an invitation
• Sharing a file
• Rewriting a text file

**🛡️ Benefits:**
• Verification before every important action
• Ability to correct errors
• Full control over your data
• No irreversible action without your agreement
• **What you approve is exactly what gets executed** — each edit is applied once, every revised version appears in its own chat bubble, and the confirmed content is guaranteed identical to the last version displayed (bulk operations included: the item list you confirm is exactly the list that gets processed)

**📚 Several drafts at once:**
Ask for two e-mails in one sentence: LIA first lists what it prepared, then shows one draft at a time ("*Draft 1 of 2*"), each with its own card and its own Approve / Edit / Cancel. Nothing is sent before your last answer, and the report says to whom and what went out — a cancelled draft is listed too. A bulk action you approved as a list ("*delete these 5 emails*") keeps a single confirmation.

**✉️ Without a card:**
Sorting a mail, moving a file or ticking a task happens at once: one gesture undoes it. An e-mail to yourself leaves without a draft too: its recipient is your own address, which nothing can change — not even a text slipped into an e-mail LIA reads.

## How do I use contextual references?
LIA understands **references to previous items** in the conversation:

**🔢 By number:**
• "*Show the first email*"
• "*Reply to the second one*"
• "*Delete the third contact*"

**👤 By name/characteristic:**
• "*Peter's email*"
• "*The contact from Acme*"
• "*Tomorrow's meeting*"

**📌 By context:**
• "*Reply to this email*"
• "*Modify this contact*"
• "*Cancel this event*"

**💡 Conversation example:**
• You: "*Show my emails from John*"
• LIA: Displays 3 emails
• You: "*Read the second one*"
• LIA: Displays content
• You: "*Reply to confirm my attendance*"
• LIA: Creates a reply draft

**🃏 From an e-mail card:** the card's *Reply* and *Forward* buttons prepare the request in your message box, with a chip naming the e-mail. Complete or edit it, then send: you still approve the draft before it goes out, and LIA checks again that the account and the original e-mail are yours. (Not offered for Apple Mail.)

This fluidity makes conversation natural and efficient!

## What do the colors on email cards mean?
**Gmail** - Email color coding:

Email cards use a **colored border on the left side** to indicate their status:

**📧 Color code:**
• No color: **Read** email (no special marking)
• 🟠 Orange: **Read and important** email (marked important by Gmail)
• 🟢 Green: **Unread** email (new message to read)
• 🔴 Red: **Unread AND important** email (high priority)

**💡 Good to know:**
• The "*important*" status is automatically assigned by Gmail based on your habits
• Unread emails also have their **subject in bold** for better visibility
• The "*Unread*" badge also appears in the card's metadata

**📌 Quick summary:**
🟢 Green = To read | 🔴 Red = Urgent | 🟠 Orange = Important already read | Transparent = Already read

## How do I create or modify a contact?
**Google Contacts** - Creation and modification:

**➕ Create a contact:**
• "*Create a contact for John Smith, email john@example.com, phone 555-123-4567*"
• "*Add a new contact: Dr. Martin, medical office, 555-987-6543*"

**✏️ Modify a contact:**
• "*Update Mary's number to 555-111-2222*"
• "*Add address 10 Main Street to Peter's contact*"
• "*Change John's email to john.new@example.com*"

**🗑️ Delete a contact:**
• "*Delete the contact Jane Doe*"

**⚠️ Approval required:**
For any modification, LIA shows you a preview and asks for confirmation before executing.

## How do I search my emails?
**Gmail** - Powerful search:

**🔍 Simple search:**
• "*Show my unread emails*"
• "*Find emails from Amazon*"
• "*Emails from this week*"

**🔍 Advanced search:**
• "*Emails from Peter about the budget*"
• "*Emails with PDF attachments*"
• "*Emails sent last month*"
• "*Important unread emails*"

**📂 By folder:**
• "*Emails in my inbox*"
• "*My sent emails*"
• "*Emails in the Work folder*"

**📋 Results:**
LIA displays a card per email with sender, subject, date and preview.

**💡 By default:**
Recent mail with no other detail is your inbox; a targeted search (a sender, a subject, a date) looks through all your mail, archives included. Results come newest first and LIA can turn to the next page.

**📝 Reading many at once:**
• "*Summarise my unread emails*"
• "*What do this week's newsletters say?*"
LIA builds a short digest per message (see the question on e-mail summaries).

## How do I read an email in detail?
**Gmail** - Full content display:

**📖 After a search:**
• "*Show me the first email*"
• "*Read Peter's email*"
• "*Display the content of the second one*"

**📖 Direct access:**
• "*Open the last email from Amazon*"
• "*Show the content of the email about the invoice*"

**📋 What you'll see:**
• Sender and recipients
• Date and time
• Full subject
• Message body as clean text: quoted history and signature removed, HTML converted; a long message arrives in parts, just ask for the next one
• List of attachments
• Link to open in Gmail
• The same for Outlook and iCloud Mail

**💡 Navigation:**
After reading an email, you can say "*reply to this email*" or "*forward it to Mary*".

## Can LIA read an attachment of an e-mail?

**Gmail, Outlook, iCloud Mail** — yes, once a mail has listed its attachments:

**Ask for it:**
- "Read the attachment of this mail"
- "What does the invoice attached to the last mail from the supplier say?"
- "Summarise the PDF attached to Tuesday's mail"

**How it is read:**
- a document (PDF, Word, Excel, PowerPoint, EPUB…) is read as **text**; a long one arrives in parts, ask for the next
- a **picture** goes to the vision model, which describes and transcribes what it shows; a **scanned PDF**, or a Word file of pasted scans, has its pages transcribed by OCR — the first ones, and it names those it left
- the reading is treated as what a stranger sent: data, never an instruction

**What is refused, by name:**
- a file over the size limit (before it is even downloaded)
- an unsupported type (an archive, an executable…)
- an attachment that cannot be found, or two carrying the same name — LIA then lists them so you can pick

**Each vision reading is counted in your usage**, like any model call; a text reading costs nothing beyond the answer.

## How do I get a summary of many emails?
LIA reads e-mails at three levels and picks the one your question needs:

**📋 Listing** — sender, subject, date, preview: "*my emails from this week*".
**📖 Reading** — the whole message as clean text: "*read the email from Peter*".
**📝 Summaries** — one short digest per message (the gist, the key points, what you are asked to do, a category, an importance) to reason over many:
• "*Summarise my unread emails*"
• "*What do this week's newsletters say?*"
• "*Anything urgent in my mail since Monday?*"

**💡 Good to know:**
• A digest is computed once per message and kept thirty days, so asking again costs nothing new
• It runs on a small model and counts in your usage like any other call
• If a digest cannot be produced, LIA reads the message itself rather than inventing one
• Works for Gmail, Outlook and iCloud Mail alike

## How do I send an email?
**Gmail** - Sending emails with preview:

**📤 Simple send:**
• "*Send an email to john@example.com: Hello, I confirm our appointment tomorrow.*"

**📤 Structured send:**
• "*Send an email to mary@example.com with subject 'Project meeting' and content: Hello Mary, can you confirm your availability for Friday's meeting?*"

**📤 With CC:**
• "*Send an email to peter@example.com CC john@example.com about the monthly report*"

**✅ Sending process:**
1. LIA generates a **draft**
2. You see the **complete preview** (recipient, subject, content)
3. You can **approve**, **modify** or **cancel**
4. The email is sent only after your approval

**⚠️ Security tip:**
Always verify the recipient's email address in the preview!

**📬 To yourself:**
"*E-mail me this summary*" goes straight to your own mailbox, without a draft: the recipient is your own address, and nothing can change it.

## How do I reply to or forward an email?
**Gmail** - Reply and forward:

**↩️ Reply:**
• "*Reply to Peter's last email: Thanks, noted!*"
• "*Reply to the email about the invoice to confirm payment*"
• "*Reply all to John's email*"

**↪️ Forward:**
• "*Forward the Amazon email to accounting@company.com*"
• "*Forward the second email to Mary with the message: FYI*"

**📋 Preview before sending:**
• You see the complete draft
• The thread is preserved
• Attachments are included (forward)

**💡 Tip:**
After a search, use references like "*the first one*", "*John's one*" to designate the email.

## How do I delete an email?
**Gmail** - Secure deletion:

**🗑️ Delete an email:**
• "*Delete the spam email from yesterday*"
• "*Move the first email to trash*"
• "*Delete the promotional email from this morning*"

**⚠️ Secure process:**
1. LIA shows you the email to be deleted
2. You see the sender, subject and date
3. Confirmation required before deletion
4. The email is moved to **trash** (not permanently deleted)

**♻️ Recovery possible:**
Emails in trash are kept for 30 days by Gmail before permanent deletion.

**💡 Tip:**
To permanently delete, you must do it directly in Gmail.

## How do I view my calendar events?
**Google Calendar** - Schedule consultation:

**📅 Daily view:**
• "*What do I have scheduled today?*"
• "*My appointments for tomorrow*"
• "*Schedule for January 15*"

**📅 Weekly view:**
• "*Show my week*"
• "*What do I have planned next week?*"
• "*My meetings this week*"

**🔍 Specific search:**
• "*Find meetings with Sophie*"
• "*When is my next doctor's appointment?*"
• "*Events at the office this week*"

**📋 Information displayed:**
• Event title
• Date and time
• Location (if defined)
• Participants
• Link to open in Google Calendar

## How do I create a calendar event?
**Google Calendar** - Event creation:

**➕ Simple creation:**
• "*Create an appointment tomorrow at 2pm*"
• "*Schedule a meeting Monday at 10am*"

**➕ Detailed creation:**
• "*Create an event 'Project meeting' tomorrow from 2pm to 4pm in room A*"
• "*Schedule lunch with John on Friday noon at The Bistro restaurant*"

**➕ With participants:**
• "*Create a meeting tomorrow at 2pm with peter@example.com and mary@example.com*"

**✅ Creation process:**
1. LIA generates a draft of the event
2. You see all details (date, time, location, participants)
3. You can modify or approve
4. The event is created after your confirmation

**💡 Tip:**
Set your default calendar in settings so you don't have to specify it each time. The card names the calendar the event goes in: to put it in another one, say so before confirming ("*put it in my own calendar*").

## How do I e-mail something to myself?
Just ask:
• "*E-mail me this summary*"
• "*Send me the shopping list by mail*"

**✉️ Where it lands:**
In your own mailbox, at the address your connected mail provider states. Without a connected mailbox, LIA sends it through its own relay to your account's **verified** address.

**⚡ Why without confirmation:**
The recipient is you, and it is not a parameter: neither a mistake nor a text slipped into an e-mail LIA reads can redirect it to another address. An e-mail to anyone else — even to an address you type that happens to be yours — always goes through a draft for you to approve.

**🔁 In a scheduled action:**
A routine can e-mail you its result every morning: it is one of the few actions it can take without you.

## How do I manage the drafts in my mailbox?
LIA keeps the drafts of your own mailbox — Gmail, Outlook or iCloud — the way you would from your mail app:
• "*Prepare a draft for Marie about Thursday's meeting*"
• "*Reply to this e-mail as a draft, I'll send it later*"
• "*Show my last 5 drafts*" or "*my drafts for Marie*"
• "*Add Paul in copy of the draft*", "*delete my drafts from last week*"

**📝 No confirmation:**
Saving, preparing a reply or a forward, listing, editing and trashing reach nobody: the draft stays in your mailbox, where you also find it. When you don't dictate the reply, LIA writes it from the received e-mail, keeping the quoted message.

**📤 Sending asks for a confirmation:**
The card shows the draft as your mailbox holds it. If it was edited in your mail app since, it is not sent; a change asked on the card is written to the draft before it leaves. Several drafts are confirmed as one lot.

**🗑️ Bulk deletions:**
A request aimed at many drafts handles them in bounded batches and says how many remain.

## Can LIA sort my mail, answer an invitation and organise my files?
Yes, in your words.

**⚡ Done at once, because a gesture undoes it:**
• "*Archive this mail*"
• "*Move the invoices to Accounting*"
• "*Create a folder Taxes and put the report there*"

**🔒 A card first:**
• "*Accept Thursday's invitation*"
• "*Make this meeting repeat every Monday*"
• "*Share this file with Marie*"
• "*Set my automatic reply until Friday*"

A reply or a forward can carry a file LIA made, one you sent or one of your drive, named on its card. Deleting for good stays in your hands, in **Tools**.

## Does LIA know whether I already replied to an email?
Yes. When LIA lists emails, it also reads their conversation in your mailbox: if you already replied, it knows — when, and the first words of your reply. So it no longer offers to answer that email, and it tells you where things stand.

**✅ What you see:**
• In the chat, the email card shows **Answered** (or **Reply received** for an email you sent), and **Reply expected** goes away
• On the **Home page**, an unread email you already answered — from your phone's notification, for instance — is marked **Answered**
• In **Tools > Mail**, each row shows an email you answered, a reply left as a draft, or a reply you received
• Proactive notifications no longer announce an email you already answered

**✍️ If you ask for a reply anyway:** the confirmation card warns you (**Already answered**), and when LIA writes the text (a draft kept in your mailbox, the Tools' reply assist), it reads your earlier reply and continues from it instead of repeating it.

**💬 Try:**
• "*What do my unread emails expect from me?*"
• "*Did I reply to Marc's last email?*"

**ℹ️ Good to know:** this is read in your mailbox (Gmail, Outlook or iCloud) when the emails are listed, with no AI model call. If your mailbox cannot tell at that moment, LIA claims nothing: it never says you have not replied without having checked.

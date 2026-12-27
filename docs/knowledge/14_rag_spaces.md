# Knowledge Spaces (RAG)

## What are Knowledge Spaces?

Knowledge Spaces (RAG — Retrieval-Augmented Generation) allow you to upload your own documents to create personal knowledge bases. When you ask a question, LIA automatically searches these documents and enriches its responses with relevant content.

**Key features:**
- Upload 20+ formats: PDF, TXT, MD, DOCX, PPTX, XLSX, CSV, RTF, HTML, ODT, ODS, ODP, EPUB, JSON, XML and pictures read by OCR
- Scanned PDFs and photos of pages (JPG, PNG, WEBP, GIF, HEIC, TIFF, BMP) are read by OCR
- Automatic chunking and indexing via Gemini embeddings
- Hybrid search (semantic + the question's rare words) for optimal relevance; an administrator may also turn on a reranking of the passages found by a decision model
- Source citations in responses
- From Tools, **Keep in a space** drops a file or an attachment there

In the spaces list, search by space name or filename, including files still processing or in error. Sort by name (default), newest, most files, or active spaces first; active and inactive groups are each alphabetical. Mark a space as a favourite to keep it in its own group: it changes the list, never what LIA searches. The spaces sit right after Meetings in the menu.

## What file formats are supported?
Knowledge Spaces accept **20+ formats**:
- **PDF** — text extraction via PyMuPDF, its tables drawn as a grid read row by row; its scanned pages are read by OCR
- **TXT** — plain text files
- **Markdown (.md)** — documentation and notes
- **DOCX** — Microsoft Word documents
- **PPTX** — PowerPoint presentations
- **XLSX** — Excel spreadsheets
- **CSV** — tabular data
- **RTF** — Rich Text Format
- **HTML** — web pages
- **ODT / ODS / ODP** — LibreOffice documents
- **EPUB** — e-books
- **JSON** — structured data
- **XML** — structured markup
- **Pictures** (JPG, PNG, WEBP, GIF, HEIC, TIFF, BMP) — a photo or a scan of a page, read by OCR

**Limits:** maximum 20 MB per file, up to 50 documents per space, and 10 spaces per user.

## How does document processing work?
When you upload a document, LIA processes it in the background:

- **Text extraction** — content is extracted based on file type; a PDF's tables drawn as a grid are read as tables, row by row, each value in its column
- **Chunking** — text is split into overlapping segments (1000 characters with 200 overlap)
- **Embedding** — each chunk is converted to a vector using Google Gemini's embedding model
- **Indexing** — vectors are stored in PostgreSQL (pgvector) for fast similarity search
The document status changes from *processing* to *ready* when complete. If an error occurs, the status shows *error* with details.

## How do I activate or deactivate a space?
Each space has an **activation toggle**. When a space is active, its documents are included in RAG searches during conversations.**Tips:**
- Only activate spaces relevant to your current work to improve relevance
- An indicator in the chat header shows how many spaces are active
- Click the indicator to quickly manage your spaces
- Deactivating a space does not delete any data — you can reactivate it anytime

## How does hybrid search work?
LIA combines two signals, but they do not carry the same weight.
- **Semantic search decides** — multilingual vector embeddings compare the *meaning* of your question with each passage (cosine similarity). That score alone determines whether an excerpt is relevant.
- **Rare words break ties** — words of your question that few of your passages contain add a bounded bonus that can lift a literal occurrence above a near-tie. On their own, they can neither admit nor evict an excerpt.
- **Reranking, when the administrator turns it on** — a decision model rereads each passage found and judges whether it holds the answer and whether it serves it. The passages are then served in that order. Two other kinds of passages may enter if they pass the same judgement: the best ones found by their rare words, and the ones closest to your question in the first documents found, which helps when you name a document. What a search found is kept; only the excerpts added to a message on their own are set aside when they do not serve the answer. Should it fail, the usual order is served.

This separation came out of a fix: blending both signals in comparable shares discarded one correct answer in three as soon as the question's language drifted from the documents'.The relevance threshold was recalibrated across the **six languages** on real corpora. Space-less scripts (Chinese, Japanese, Korean) are split into character bigrams, without which a whole sentence would count as a single word.**Quality controls:** semantic relevance threshold, token budget limit (2000 tokens max), and configurable number of excerpts per query.

## How much does RAG cost?
RAG uses Google Gemini embeddings, which have a small cost:
- **Indexing** (upload) — one-time cost per document, using gemini-embedding-001
- **Search** (each query) — embedding of your question (~few tokens per query)

Costs are **fully tracked** and visible in the assistant message cost breakdown and your usage dashboard. The RAG embedding cost appears under the gemini-embedding-001 model.**Cost:** the amount depends on the text processed and the configured model tariff. Reindexing generates new embedding costs.

## How does folder sync work?
You can link folders of your drive, Google Drive or OneDrive, to your knowledge spaces. Click **'Link Folder'**, browse your Drive and select a folder: LIA walks it **as a tree, sub-folders included**, lists the supported files, downloads them and processes them through the same indexing pipeline. A folder inside an already linked one — or above it — is refused rather than indexed twice.

Use **'Sync Now'** to update — LIA detects new, modified and deleted files automatically. Past a number of files (10 by default, a setting of the instance), the button first shows the **exact count** of files about to be indexed — new, modified, unchanged, unsupported, and what the space cannot hold — and waits for your confirmation; a walk cut by a bound says "at least".

**Key details:**
- Supports Google Docs, Sheets and Slides via API export; shortcuts are not followed
- Per-file error isolation — one failed file does not block others; an unreadable sub-folder is counted and skipped
- Every synchronisation, manual or automatic, leaves its line in "What LIA consulted"
- Feature flag: RAG_SPACES_DRIVE_SYNC_ENABLED; threshold: RAG_DRIVE_SYNC_CONFIRM_THRESHOLD

## Can I ask the assistant about its own features?
Yes! LIA has a **built-in knowledge base** that lets it answer questions about itself directly in conversation:

**🧠 How it works:**
• LIA automatically detects when you ask about the app ("*What can you do?*", "*How do I connect my calendar?*")
• It searches its FAQ knowledge base — the same questions and answers as the Help page — using the same hybrid search as user spaces
• An **App Identity Prompt** describing all capabilities is injected into the response

**⚡ Zero overhead:**
This only activates when you ask about the app. Normal queries (emails, calendar, etc.) are not affected at all.

**🔧 Admin features:**
Administrators can manage system knowledge spaces in **Settings › Administration › System RAG admin**:
• View staleness status (content hash comparison)
• Trigger a manual rebuild — the button reports which of three things happened: rebuilt, already up to date, or a rebuild already in progress
• The corpus is checked at every start against both the source files and what is actually stored, so a corpus that has drifted is repaired rather than served
• If a rebuild cannot run, the previous version keeps answering and the failure is reported instead of passing unnoticed

## Can LIA search my documents on its own?
Yes. Your document spaces are now an **active domain**: beyond the automatic context injection, the planner can decide to search them — with derived queries, several passes if needed, and combinations with other sources: « compare the PDF quote with what Paul sent by email » chains a document search and an email search.

The « Documents » briefing card also shows your latest modified files, on Google Drive or OneDrive — one click to summarize in chat, or open directly in your drive.

## Can I download, move or delete several documents?
Yes. Every document in a space offers **Download** — the original file, under its original name — and ticks to act on several at once. A selection can be **downloaded as one zip archive**, **moved to another space** or **deleted** in one go. Where Writing is offered, a text, Markdown or Word document also carries **Open in Writing**, left of its download: a copy of it opens as your draft in Writing, the space untouched.

A move takes everything with it: the row, the index the search reads and the file itself — after which the document answers from its new space, and only from there. What stays put is what LIA maintains for you: documents synced from a drive folder (Google Drive or OneDrive) and meeting minutes, which belong to their source.

Every batch tells you what it did and what it left aside, with the reason — target space full, document still being indexed, document managed elsewhere. And nothing moves during a general reindex: LIA would rather refuse cleanly than move a document the engine is re-reading.

## Can a space follow a Gmail label?
Yes, when the administrator has switched the capability on. A space can follow one of **your own Gmail labels**: every conversation you label becomes a document of that space, searchable weeks later like any other.

**You decide, with a gesture you already know:**
- label a thread in Gmail → it joins the space
- remove the label → the document leaves at the next pass

**What is copied:** the subject as the title, the messages in order, and the **names** of attachments — never their content. Your whole mailbox is never indexed: only labelled threads are, and that is the point — a second copy of an entire personal archive would cost more to protect than it returns in answers. LIA knows which message each passage of a thread comes from: who sent it, and when.

In the space you see the label, its state, how many threads are indexed, and two actions: sync now, or stop following it — keeping the documents or deleting them with it.

## Why is a document "in error", and can LIA read a scanned PDF?

Under the document's row, LIA now tells you why it could not be indexed, in your language: file gone from the server, text impossible to extract, file too large once unzipped (an Office, OpenDocument or EPUB document declaring more than a space reads), no text found, document too long for the space's passage limit, or indexing abandoned after repeated failures (for example an unavailable embedding service — delete the document and upload it again).

**Scanned PDFs and photos of pages are read.** An AI model that reads pictures transcribes their pages one at a time (OCR): a PDF is judged page by page and only its scanned pages are sent; a photo of a page, or a Word file made of pasted scans, is read the same way. Under the document you see how many pages were read like this, the tokens and what it cost, beside the indexing cost; it counts in your usage like any model call and appears in your register of what LIA did. A page that could not be read is named, and the text says where.

**Limits:** a document with more pages of pictures than your instance reads at once is refused rather than indexed in part — split it into smaller files. A scan added before LIA could read scanned pages says so: add it again to have it read. When LIA reads a file during a conversation (a file of your drive, a mail's attachment, a document joined to a message), it reads its first pages of pictures and names the others; add the document to a space to have it read whole.

## Can I ask for something built on everything my documents contain, not just excerpts?
Yes. A precise question only needs a few passages. A request about **everything several documents contain** is handled differently:
- LIA finds the documents concerned in your active spaces, from their content or from the name of a space
- Each one is read **whole**, and what is drawn from it is checked line by line against the document
- The page, the table or the file takes that data as it is, with nothing retyped

For example: "Make a page with every line invoiced this year, filterable by supplier", "Make an Excel workbook of all the statements in my Accounting space", "List every decision taken in the 2025 meeting minutes".

LIA tells you which documents the result rests on, and whether some lines could not be placed. If a document should not have been part of it, say so and ask again. A page is also tried out before it is shown to you, and you are told what does not work in it.

It takes a few minutes and costs more than a question, depending on the number of documents; the cost is shown as usual. ReAct mode suits it best; in Automatic mode, LIA picks it for these requests.

## A document says « Original lost » — what does it mean?

The file the document was made from is no longer stored on the server — for example after a server update that kept no copy of it. The document is **still searched**: LIA keeps the passages it reads. It can no longer be **downloaded** or **attached** to a message, so it is marked everywhere it is listed, with how it comes back.

**How it comes back:**
- a file **you uploaded**: add it to its space again
- a **Drive file**, a **Gmail thread**, **meeting minutes** or a **kept answer**: an administrator brings it back from **Settings → System RAG admin → Lost originals** — an unchanged document only gets its file back; one that changed meanwhile is indexed again

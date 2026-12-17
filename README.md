# MOHAIS-_PROJECT
# RecordLink

**OCR-powered historical NRC records digitisation and retrieval system**  
Built for the Ministry of Home Affairs and Internal Security (MoHAIS) as part of the **AI for Public Good Challenge** (Team Ubuntu AI – winners).

RecordLink helps turn physical historical National Registration Card (NRC) archives into searchable, verifiable digital records.

---

## The Problem

Historical NRC records in Zambia are often stored in physical archives. Retrieving a record can require manual searching through large volumes of paper files. This is slow, error-prone, and difficult when the exact NRC number is unknown.

## What RecordLink Does

RecordLink is a working prototype that:

- Accepts scanned NRC documents (single or batch upload)
- Uses OCR to extract key information (NRC number, names, dates, etc.)
- Allows authorised officers to review and correct extracted data before it becomes a confirmed record
- Supports searching by multiple fields (not only NRC number)
- Provides role-based access control (officers, reviewers, auditors)
- Maintains audit trails of important actions
- Processes documents locally to protect sensitive data

---

## Key Features

| Feature                    | Description                                      |
|---------------------------|--------------------------------------------------|
| Document Upload           | Single and batch upload (up to 50 records)       |
| OCR Extraction            | PaddleOCR + Tesseract                            |
| Human Verification        | Review & correct before records are confirmed    |
| Multi-field Search        | Search beyond just NRC number                    |
| Role-based Access         | Officers, reviewers, auditors                    |
| Audit Logging             | Traceable actions for accountability             |
| Local Processing          | Sensitive data stays on the system               |

---

## Technology Stack

- **Backend:** Python, Flask
- **Database:** SQLite
- **OCR:** PaddleOCR, Tesseract
- **Image Processing:** OpenCV, Pillow
- **Document Handling:** PDFium
- **Authentication & Security:** Password hashing + role-based access control

---

## Project Structure


# SchoolDesk: School Management System

A web-based application that helps schools manage students, teachers, attendance, fees and examination results in one place.

## Features

| Module | Capabilities |
|---|---|
| **Dashboard** | Student and teacher counts, daily attendance, monthly fee collection and exam performance |
| **Students** | Add, edit, search and filter, Active/Inactive status, printable student report |
| **Teachers** | Teacher records, status management and attendance |
| **Attendance** | Class-wise marking, history and date range reports |
| **Fees** | Monthly, annual, admission and paper fees, partial payments and printable receipts |
| **Examinations** | Exams, subjects, marks entry, grading and printable result cards |
| **Settings** | Password change and database backup |

## Security
- Hashed passwords
- CSRF protection on all forms
- Server-side input validation
- Protection against deleting records with linked history

## Tech Stack
- **Backend:** Python, Flask
- **Database:** SQLite
- **Frontend:** HTML, CSS, JavaScript, Bootstrap

## Getting Started

### Requirements
- Python 3.10 or newer
- An internet connection (for installation and interface libraries)

### Quick Start (Windows)
Double-click `start.bat`. The first run sets up the environment automatically.

### Manual Setup
```bat
py -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python app.py
```

Then open http://127.0.0.1:5000

### Default Login
| Username | Password |
|---|---|
| `admin` | `School@123` |

Change the password from **Settings** after your first login.

## Roadmap
- School branding (name and logo)
- Payment cancellation with audit record
- Bulk fee generation by class
- Role-based logins (Admin, Accountant, Teacher)
- Fee defaulter reports and class promotion

## Project Status
This project runs locally and is under active development. Further security and deployment work is required before public hosting or use with real school data.

## Author
Developed by **Khansa Wali**
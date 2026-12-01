{
    "name": "bpro Report Kit — Traceable PDF & Excel Output",
    "summary": "Every PDF, Excel and list export carries a reference, barcode, "
               "print date/time and a professional file name - and is logged",
    "description": """
One shared standard for everything this suite hands out as a file:

* Every bpro PDF report (payslip, Form 16, offer / appointment /
  confirmation letters, HR letters, F&F statement) is stamped on every
  page with a Code 128 barcode of its reference, the print date and
  time (to the second, IST), who printed it and "Page X of Y".
* Downloads get structured, sortable file names
  ``<Company>_<Report>_<Subject>_<YYYY-MM-DD>_<HHMM>_<Ref>.pdf`` instead
  of ``Payslip.pdf``; the same reference is inside the file.
* Every list export (Excel/CSV) is named the same way and its workbook
  gets a "Document details" sheet carrying the barcode.
* Dashboard blocks can be downloaded as a branded PDF or Excel file
  (see bpro_hcm_dashboard).
* Every file handed out is entered in a read-only Report Register
  (reference, who, when, what, how many records, SHA-256 of the file),
  so any paper or file can be traced back from its reference.
""",
    "version": "18.0.1.0.0",
    "category": "Human Resources",
    "author": "Dr. Babu & bpro Technologies",
    "website": "https://www.bpropms.com",
    "license": "LGPL-3",
    "depends": ["hr", "bpro_base"],
    "data": [
        "security/ir.model.access.csv",
        "security/bpro_report_log_rules.xml",
        "views/bpro_report_log_views.xml",
    ],
    "installable": True,
}

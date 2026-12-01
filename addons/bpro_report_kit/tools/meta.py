from dataclasses import dataclass, field
from datetime import datetime


@dataclass
class DocMeta:
    """Everything a stamp / document-details sheet prints about one file."""
    ref: str
    title: str
    company: str
    user: str
    printed_at: datetime            # timezone-aware, user's local time
    tz_label: str = "IST"
    subject: str = ""
    file_name: str = ""
    parameters: list = field(default_factory=list)   # [(label, value)]
    records: int = 0

    @property
    def printed_text(self):
        return self.printed_at.strftime("%d-%b-%Y %H:%M:%S ") + self.tz_label

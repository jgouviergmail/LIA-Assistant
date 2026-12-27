"""What the model reads of a result that carries an SMS page beside other evidence."""

from datetime import UTC, datetime
from uuid import uuid4

from src.domains.agents.sms.model_output import SmsModelToolOutput
from src.domains.agents.sms.projection import project_page
from src.domains.sms.read_schemas import SmsPage


def test_360_sms_wrapper_preserves_other_bounded_relation_evidence():
    page = project_page(
        SmsPage(items=[], total=0, revision=7, as_of=datetime.now(UTC)), owner=uuid4()
    )
    output = SmsModelToolOutput.data_success(
        message="360 overview",
        structured_data={
            "sms_archive": page.model_dump(mode="json"),
            "emails": [{"subject": "OTHER_RELATION_EVIDENCE"}],
        },
    )
    assert "OTHER_RELATION_EVIDENCE" in str(output)

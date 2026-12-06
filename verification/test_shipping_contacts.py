"""Provider contact links cannot carry malformed URLs or dialling commands."""

import pytest

from api.modules.shipping.contacts import details


def test_normal_courier_details_and_rider_phone_preference():
    assert details(
        {
            "tracking_url": "https://courier.example/track/ABC?parcel=2",
            "courier": {"email": "support@example.com", "phone": "08012345678"},
            "rider_info": {"phone": "+234 (801) 234-5678"},
        }
    ) == {
        "tracking_url": "https://courier.example/track/ABC?parcel=2",
        "courier_phone": "+2348012345678",
        "courier_email": "support@example.com",
    }


@pytest.mark.parametrize(
    "url",
    [
        "https://",
        "https://user:password@example.com/track",
        "https://example.com/\ntrack",
        "https://example.com:99999/track",
        "https://example.com\\@evil.example",
        "javascript:alert(1)",
        "http://courier.example/track",
    ],
)
def test_malformed_tracking_destinations_are_not_exposed(url):
    assert details({"tracking_url": url})["tracking_url"] is None


@pytest.mark.parametrize(
    "phone",
    ["*123#", "08012345678;123", "+234123\n45678", "call me", "12", {}, 123456789],
)
def test_non_phone_commands_or_ambiguous_values_are_not_exposed(phone):
    assert details({"courier": {"phone": phone}})["courier_phone"] is None


def test_bad_contacts_do_not_hide_good_tracking_or_raise():
    assert details(
        {
            "courier": {"email": "person@example.com?bcc=other@example.com"},
            "rider_info": [],
            "tracking_url": "https://courier.example/ABC",
        }
    ) == {
        "courier_phone": None,
        "courier_email": None,
        "tracking_url": "https://courier.example/ABC",
    }
    assert details(None) == {
        "courier_phone": None,
        "courier_email": None,
        "tracking_url": None,
    }


def test_rider_contact_uses_documented_nested_courier_shape():
    result = details(
        {
            "courier": {
                "phone": "08012345678",
                "rider_info": {"phone": "+234 (802) 111-2222"},
            }
        }
    )
    assert result["courier_phone"] == "+2348021112222"

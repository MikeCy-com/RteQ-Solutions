import pytest

from file_revision_policy import customer_revision_request_is_open, quote_version_matches


@pytest.mark.parametrize('status', ['pending', 'approved', 'awaiting_quote', 'quote_issued', 'accepted'])
def test_open_customer_revision_states_block_another_request(status):
    item = {'customer_revision_requests': [{'id': 'request-1', 'status': status}]}
    assert customer_revision_request_is_open(item)


@pytest.mark.parametrize('status', ['declined', 'cancelled', 'completed'])
def test_closed_customer_revision_states_allow_a_new_request(status):
    item = {'customer_revision_requests': [{'id': 'request-1', 'status': status}]}
    assert not customer_revision_request_is_open(item)


def test_quote_response_must_match_the_current_integer_version():
    quote = {'id': 'request-1', 'status': 'quote_issued', 'quote_version': 3}
    assert quote_version_matches(quote, 3)
    assert not quote_version_matches(quote, 2)
    assert not quote_version_matches(quote, True)
    assert not quote_version_matches({'id': 'request-1', 'status': 'quote_issued'}, 1)

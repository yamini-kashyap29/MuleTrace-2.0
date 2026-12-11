from demo_gateway.investigation.mappers import derive_trace_params_from_status


def test_no_seed_before_settlement():
    status = {
        "scenario_id": "SCN-06",
        "seed_txn_id": "TXN-1",
        "events_processed": [
            {"txn_id": "TXN-1", "status": "PENDING", "dst_account_token": "tok_a"}
        ],
    }
    assert derive_trace_params_from_status(status) is None


def test_derives_trace_params_after_seed_settlement():
    status = {
        "scenario_id": "SCN-06",
        "seed_txn_id": "TXN-1",
        "events_processed": [
            {
                "txn_id": "TXN-1",
                "status": "SETTLED",
                "dst_account_token": "tok_pytm",
                "effective_ts": 1000,
                "ledger_event_order": 1,
            },
            {
                "txn_id": "TXN-2",
                "status": "HELD",
                "dst_account_token": "tok_icic",
                "effective_ts": 1005,
                "ledger_event_order": 2,
                "accepted_event_order": 2,
            },
        ],
    }
    params = derive_trace_params_from_status(status)
    assert params["account_token"] == "tok_pytm"
    assert params["query"]["seed_txn_id"] == "TXN-1"
    assert params["query"]["start_ts"] == 1000
    assert params["query"]["as_of_ts"] == 1005
    assert params["query"]["as_of_order"] == 2
    assert params["query"]["data_context"] == "SCENARIO_REPLAY"

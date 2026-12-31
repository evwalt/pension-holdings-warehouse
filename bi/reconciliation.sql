select accession, filing_date, report_date, cover_period, sec_period, xml_period,
    period_conflict, report_date_off_quarter_end, duplicate_prior_accession, selection_status,
    amendment_kind, applied_kind, amendment_decision,
    stated_count, parsed_count, entry_delta, quarantined_count,
    stated_value, parsed_value_as_filed, value_delta_as_filed, value_multiplier, unit_reason,
    stated_multiplier, stated_unit_reason, tolerance_usd, value_delta_usd, reconciliation_status
from warehouse.filing_audit
order by filing_date desc, accession

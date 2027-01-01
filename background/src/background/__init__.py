"""Manual or scheduled AI preview worker. Local activity summaries remain independent."""
import asyncio
from background import review, ledger
from background.utils.log import acknowledge, cache_path, get_log_data


PROVIDER_TIMEOUT = 60


async def process_batch(permitted=None):
    generation = review.consent(cache_path)
    if not generation:
        return "disabled"
    with ledger.ownership(cache_path) as owned:
        if not owned:
            return "busy"
        records, position = get_log_data()
        with review.state(cache_path) as con:
            pending = ledger.batch(con, "ai", records)
            keys = []
            for event, row in pending.items():
                if review.counts([row]):
                    keys.append(event)
                else:
                    ledger.finish(con,"ai",event,"excluded")
        if not keys:
            acknowledge(position)
            return "excluded" if records or pending else "empty"
        from background.graph import summarize
        if review.consent(cache_path) != generation or (permitted and not permitted()):
            return "disabled"
        events = review.counts([pending[k] for k in keys])
        summary = await asyncio.wait_for(summarize(events), timeout=PROVIDER_TIMEOUT)
        review.stage(cache_path, generation, summary, events, keys)
        acknowledge(position)
        return "pending"


def main():
    try:
        result = asyncio.run(process_batch())
    except Exception:
        raise SystemExit("Memory preview failed. Check the workspace and provider settings.") from None
    print("Memory preview:", result)

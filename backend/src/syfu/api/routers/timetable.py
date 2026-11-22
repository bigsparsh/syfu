from fastapi import APIRouter, HTTPException, status

from syfu.api.routers._common import (
    DeleteRequest,
    MessageResponse,
    loads,
    new_prompt_id,
)
from syfu.schemas.timetable import (
    TimeSlotSchema,
    TimeTableSchema,
    UpdateTimeSlotSchema,
    UpdateTimeTableSchema,
)
from syfu.tools.timetable import (
    create_time_slots,
    create_timetables,
    delete_time_slots,
    delete_timetables,
    get_time_slot_by_id,
    get_time_slots,
    get_time_slots_by_timetable,
    get_timetable_by_id,
    get_timetables,
    update_time_slots,
    update_timetables,
)

timetable_router = APIRouter(tags=["timetable"])


@timetable_router.get("/timetables")
def list_timetables():
    """Get all timetable days, each with its nested `slots` (delegates to `get_timetables`)."""
    return loads(get_timetables.func(prompt_id=new_prompt_id()))


@timetable_router.get("/timetables/{timetable_id}")
def get_timetable(timetable_id: str):
    """Get a single timetable day with its slots (delegates to `get_timetable_by_id`)."""
    result = loads(get_timetable_by_id.func(timetable_id, prompt_id=new_prompt_id()))
    if not result or isinstance(result, str):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Timetable with id {timetable_id} not found",
        )
    return result


@timetable_router.get("/timetables/{timetable_id}/slots")
def list_timetable_slots(timetable_id: str):
    """Get the time slots of one timetable day (delegates to `get_time_slots_by_timetable`)."""
    result = loads(
        get_time_slots_by_timetable.func(timetable_id, prompt_id=new_prompt_id())
    )
    if isinstance(result, str):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=result
        )
    return result


@timetable_router.post("/timetables", status_code=status.HTTP_201_CREATED)
def create_new_timetables(payload: TimeTableSchema):
    """Create timetable days, optionally with nested `slots` (delegates to `create_timetables`)."""
    return loads(create_timetables.func(payload.timetables, prompt_id=new_prompt_id()))


@timetable_router.patch("/timetables")
def update_existing_timetables(payload: list[UpdateTimeTableSchema]):
    """Update existing timetable days (delegates to `update_timetables`)."""
    return MessageResponse(
        message=loads(update_timetables.func(payload, prompt_id=new_prompt_id()))
    )


@timetable_router.delete("/timetables")
def delete_timetables_by_ids(payload: DeleteRequest):
    """Delete timetable days (and their slots) by IDs (delegates to `delete_timetables`)."""
    return MessageResponse(
        message=loads(delete_timetables.func(payload.ids, prompt_id=new_prompt_id()))
    )


@timetable_router.get("/time-slots")
def list_time_slots():
    """Get all time slots with their `task_ids` (delegates to `get_time_slots`)."""
    return loads(get_time_slots.func(prompt_id=new_prompt_id()))


@timetable_router.get("/time-slots/{time_slot_id}")
def get_time_slot(time_slot_id: str):
    """Get a single time slot by ID (delegates to `get_time_slot_by_id`)."""
    result = loads(get_time_slot_by_id.func(time_slot_id, prompt_id=new_prompt_id()))
    if not result or isinstance(result, str):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Time slot with id {time_slot_id} not found",
        )
    return result


@timetable_router.post("/time-slots", status_code=status.HTTP_201_CREATED)
def create_new_time_slots(payload: TimeSlotSchema):
    """Create time slots, optionally with `task_ids` (delegates to `create_time_slots`)."""
    return loads(create_time_slots.func(payload.timeSlots, prompt_id=new_prompt_id()))


@timetable_router.patch("/time-slots")
def update_existing_time_slots(payload: list[UpdateTimeSlotSchema]):
    """Update existing time slots, including their `task_ids` (delegates to `update_time_slots`)."""
    return MessageResponse(
        message=loads(update_time_slots.func(payload, prompt_id=new_prompt_id()))
    )


@timetable_router.delete("/time-slots")
def delete_time_slots_by_ids(payload: DeleteRequest):
    """Delete time slots by IDs (delegates to `delete_time_slots`)."""
    return MessageResponse(
        message=loads(delete_time_slots.func(payload.ids, prompt_id=new_prompt_id()))
    )

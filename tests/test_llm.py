import asyncio

import pytest
from conftest import refuses, says
from pydantic import BaseModel

from requisight.llm import KeyRefused, LimitUsedUp, ModelError, Tool


class Size(BaseModel):
    width: int


class Room(BaseModel):
    name: str
    sizes: list[Size]


SAVE = Tool("save_room", "Saves a room.", Room)
KITCHEN = {"name": "kitchen", "sizes": [{"width": 3}]}
ASKED = [{"role": "user", "content": "Describe the room"}]


def test_schema_of_a_tool_has_no_references():
    parameters = SAVE.schema["function"]["parameters"]
    assert parameters["properties"]["sizes"]["items"]["properties"]["width"]["type"] == "integer"
    assert "$" not in str(parameters)


def test_call_of_a_tool_becomes_an_object(scripted):
    llm = scripted(lambda body, turn: says(("save_room", KITCHEN)))
    assert asyncio.run(llm.fill(ASKED, SAVE, Room)).sizes[0].width == 3
    assert llm.script.asked[0]["tools"][0]["function"]["name"] == "save_room"
    assert llm.neurons == pytest.approx(1000 * 9091 / 1e6 + 100 * 27273 / 1e6)


def test_answer_written_as_text_is_understood(scripted):
    llm = scripted(lambda body, turn: says(text='Here it is: ```json\n{"name": "hall", "sizes": []}\n```'))
    assert asyncio.run(llm.fill(ASKED, SAVE, Room)).name == "hall"


def test_wrong_shape_is_sent_back_once(scripted):
    llm = scripted(lambda body, turn: says(("save_room", {"name": "hall"} if turn == 1 else KITCHEN)))
    assert asyncio.run(llm.fill(ASKED, SAVE, Room)).name == "kitchen"
    assert "sizes" in llm.script.asked[1]["messages"][-1]["content"]
    stubborn = scripted(lambda body, turn: says(("save_room", {})))
    with pytest.raises(ModelError):
        asyncio.run(stubborn.fill(ASKED, SAVE, Room))


def test_busy_model_is_asked_again(scripted):
    busy = refuses(429, 3040, "Capacity temporarily exceeded, please try again.")
    llm = scripted(lambda body, turn: busy if turn < 3 else says(("save_room", KITCHEN)))
    assert asyncio.run(llm.fill(ASKED, SAVE, Room)).name == "kitchen"


@pytest.mark.parametrize(
    ("answer", "kind", "times"),
    [
        (refuses(429, 3036, "You have used up your daily free allocation of 10,000 neurons."), LimitUsedUp, 1),
        (refuses(401, 10000, "Authentication error"), KeyRefused, 1),
        (refuses(400, 5004, "Invalid data"), ModelError, 1),
        (refuses(500, 3043, "Internal server error"), ModelError, 4),
    ],
)
def test_problems_of_the_model_are_told_apart(scripted, answer, kind, times):
    llm = scripted(lambda body, turn: answer)
    with pytest.raises(kind):
        asyncio.run(llm.fill(ASKED, SAVE, Room))
    assert len(llm.script.asked) == times

from random import randint

from pydantic import BaseModel, Field

from agent.tools.tool import Tool


class DiceArgs(BaseModel):
    sides: int = Field(ge=1, description="The number of sides on the die")


def roll_dice(args: DiceArgs) -> str:
    return f"Rolled {randint(1, args.sides)} on a {args.sides}-sided die."


dice_tool = Tool(
    name="roll_dice",
    description="Roll one die with the given number of sides and report the result.",
    args=DiceArgs,
    execute=roll_dice,
)

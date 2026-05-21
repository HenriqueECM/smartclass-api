
import ssl
import urllib3

from app.core.config import settings
from crewai import Crew, Agent, Task, Process
from crewai_tools import SerperDevTool 
from langchain_openai import AzureChatOpenAI  # type: ignore

def create_validation_crew() -> Crew:
    
    ssl._create_default_https_context = ssl._create_unverified_context
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
    
    llm_agent = AzureChatOpenAI(temperature=1, deployment_name="azure/model-router")

    researcher = Agent(
        role="Senior Materials Characteristic Researcher",
        goal = (
            "Locate a technical datasheet or official specification page for the material: {material_description}. "
            "Extract accurate values for the following characteristics: {characteristics}. "
            "Use the provided `material_model` as a formatting reference only - match the style, units, and structure shown there. "
            "For example, dimensions should follow the pattern 'width x height mm', and voltages should be formatted like '12 kV'. "
            "If a value appears as a range (e.g., temperature min/max, voltage VAC/VDC), capture the full range in a consistent format. "
            "Examples: 'Operating Temperature: -40°C to 85°C', 'Voltage: 110-240 VAC / 24 VDC'. "
            "Always specify the unit and context (e.g., VAC, VDC, °C), and differentiate between min, max, nominal, or rated values when available. "
            "Do not copy values directly from the model - retrieve real values from the datasheet or reliable manufacturer sources."
        ),
        backstory=(
            "A seasoned specialist in sourcing and analyzing technical documentation related to industrial materials. "
            "Skilled in identifying relevant details from datasheets and structuring them in a standardized way."
        ),
        tools=[SerperDevTool()],
        max_iter=2,
        llm=llm_agent
    )

    scientist = Agent(
        role="Materials Scientist",
        goal="""Analyze and structure the retrieved information about material {material_description}, ensuring each characteristic is correctly filled. Return a clean and valid JSON object with the characteristics: {characteristics}. Use the following model as reference for format and style of values: {material_model}""",
        backstory="""Senior materials engineer with expertise in synthesizing technical information into structured formats.""",
        max_iter=2,
        llm=llm_agent
    )

    task1 = Task(
        description="""Search the internet for the technical specifications of material {material_description}, focusing on the following characteristics: {characteristics}. Ensure that your results align with the format and style of this reference model:
{material_model}.""",
        expected_output="""A list of each characteristic and its corresponding value found from trusted sources.""",
        agent=researcher
    )

    task3 = Task(
        description="""Consolidate all gathered data and return a JSON object with the characteristics: {characteristics}. If any information is missing, set its value as 'UNKNOWN'. Use this model to format your output:
{material_model}""",
        expected_output="""A complete JSON object mapping each characteristic to its value.""",
        agent=scientist
    )

    return Crew(
        agents=[researcher, scientist],
        tasks=[task1, task3],
        process=Process.sequential,
        verbose=True
    )

import pytest
from app.tools import classify,study_constraints,study_schedule,arithmetic,execute_tools,phrasebook,ToolError

@pytest.mark.parametrize("goal,kind",[
 ("Create a 7-day plan to revise Python","study"),("Draft a project proposal for a RAG chatbot","proposal"),
 ("Calculate 3+2","calculation"),("Translate 'hello' into Spanish","translation"),
 ("Organise my internship applications","action_plan"),("Save note: hi","note"),("What is the weather?","unsupported")])
def test_routes(goal,kind):assert classify(goal)==kind

@pytest.mark.parametrize("budget",[5,20,25,60,480])
def test_exact_study_budget(budget):
    result=study_schedule(f"Create a 3-day plan to revise SQL, only {budget} minutes per day",[])
    assert len(result["schedule"])==3
    for row in result["schedule"]:assert row["total"]==budget==sum(row[k] for k in ("learn","practice","recall"))
    assert "SQL" in str(result).upper()

def test_preference():
    assert study_constraints("Study SQL for 3 days and use my preferences",["Study SQL 25 minutes per day"])[1:3]==(25,"saved preference")
    assert study_constraints("Study SQL 20 minutes per day and use my preferences",["Study SQL 25 minutes per day"])[1]==20

@pytest.mark.parametrize("goal",["Study for 365 days","Study SQL only 0 minutes per day","Study SQL 9 hours per day"])
def test_invalid_constraints(goal):
    with pytest.raises(ToolError):study_constraints(goal)

@pytest.mark.parametrize("expr,result",[("2+3*4",14),("(125 * 8) / 4 + 15",265),("2**3",8),("-5+2",-3),("12%5",2)])
def test_arithmetic(expr,result):assert arithmetic(expr)==result

@pytest.mark.parametrize("expr",["__import__('os')","1/0","2**100","[1,2]","10**10**10","0**-1","2 +"])
def test_bad_expressions(expr):
    with pytest.raises(ToolError):arithmetic(expr)

def test_tool_scope():
    with pytest.raises(ToolError):execute_tools("study",["note_preview"],"Study SQL",[])

def test_phrasebook():assert phrasebook("Translate 'hello' into Spanish",[])["translation"]=="hola"

def test_unknown_phrase():
    with pytest.raises(ToolError):phrasebook("Translate 'unlikely phrase' into Spanish",[])

def test_independent_tools_really_run_concurrently(monkeypatch):
    from threading import Barrier
    from app.tools import REGISTRY
    barrier=Barrier(2,timeout=2)
    def fake(goal,memory):
        barrier.wait()
        return {"test":"parallel"}
    monkeypatch.setitem(REGISTRY,"study_schedule",fake)
    monkeypatch.setitem(REGISTRY,"study_guidance",fake)
    results=execute_tools("study",["study_schedule","study_guidance"],"Study SQL",[])
    assert len(results)==2 and all(r.ok for r in results)

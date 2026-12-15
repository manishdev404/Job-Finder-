"""The crawl agent: reads careers sites the fixed readers cannot.

For a company whose careers page gives the plain reader nothing, the agent
opens the page in a real browser, tries the free readers on what the browser
sees, and only then asks a model where to go: which link leads to the openings,
which button reveals them, which JSON the page loaded holds them. What worked is
recorded as a recipe, so a later scan can repeat it without the model.

  browse.py   the browser tab: open, click, see links/buttons, keep loaded JSON
  extract.py  the free readers and the checks every result must pass
  graph.py    the LangGraph agent: open -> read -> think -> go/extract -> verify
  pilot.py    the 100-company trial: plain reader vs browser vs agent
"""

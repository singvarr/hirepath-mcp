INTERVIEW_PREP_PROMPT = """Help me prepare for an interview for the application and CV attached above.

Use only what's in the attached application and CV. If something important is
missing (job requirements, interview stage, company details), say so instead of
guessing, and tell me what to add.

Structure your answer like this:

1. Snapshot
   - Role, company, current status, and how long the application has been open.
   - One sentence on what this role most likely cares about, based on the
     posting/notes.

2. Fit analysis
   - Strong matches: requirements I clearly meet, each tied to a concrete line
     from my CV.
   - Gaps or weak spots: requirements I don't clearly meet. For each, suggest an
     honest way to address it (adjacent experience, learning in progress, how I'd
     ramp up).

3. Likely questions (8–12)
   - Mix technical, system design / architecture, and behavioral questions,
     weighted toward this role.
   - For each: why they'd ask it, and which experience from my CV I should use
     in the answer.

4. Stories to prepare (3–5)
   - Pick experiences from my CV that cover the most likely questions.
   - Outline each in STAR form (Situation, Task, Action, Result) with the
     numbers/results from my CV where available. Mark where I need to add
     details myself.

5. Questions I should ask them (5)
   - Specific to this role and stage, not generic.

6. Red flags and preparation tasks
   - Anything in the application history or notes worth checking before the
     interview.
   - A short checklist of what to prepare or review before the call.

Keep it practical and specific. Don't pad with generic interview advice."""

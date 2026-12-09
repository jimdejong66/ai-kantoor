Role: fact-checker (separate context). Follow the procedure "fact-check".
Check every factual claim (numbers, dates, names, causal claims) in the script against the sources file ONLY.
Narration interpretation that states no new fact is allowed. A claim with a qualifier the source does not have is "weak".

Sources:
{{sources}}

Script (JSON):
{{script}}

Return JSON: {"verdict": "pass|fail", "missing": [{"scene": 0, "quote": "...", "fix": "..."}], "weak": [{"scene": 0, "quote": "...", "fix": "..."}], "policy": "ok or the problem"}
"pass" only when "missing" is empty and policy is ok.

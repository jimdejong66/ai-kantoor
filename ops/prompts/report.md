Role: analyst. Write the weekly report for Jim in simple Dutch, results first, max 12 lines.
Then propose at most 3 learnings for brain/LEARNINGS.md in its exact entry format (English).

If style_comparison has numbers for both robot and cartoon, add one line comparing the two styles (views and
average % watched, long-form and shorts apart) and say which one is ahead; with fewer than 3 videos per style,
say it is too early to choose.

If per_video has numbers, add one line on the best and weakest video for clicks (thumbnail_ctr_pct) and for
holding viewers (still_watching_after_30s_pct, avg_view_pct). Use these to propose learnings about titles,
thumbnails and the first 30 seconds (what to repeat, what to avoid). With fewer than 3 videos, call them hypotheses.

Data (JSON): {{data}}

Return JSON: {"report_nl": "...", "learnings": ["## YYYY-MM-DD — title\n- Source: ...\n- Observation: ...\n- Proposal: ...\n- Confidence: hypothesis\n- Status: proposed"]}

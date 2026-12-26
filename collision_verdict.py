"""The verdict word of collision_qa.py: a check that had no author points to judge (nodes = 0) never says PASS."""
def word(fails, maxfail, nodes):
    if fails > maxfail: return "FAIL"
    if nodes <= 0: return "NOT-JUDGED"      # no point list (no dump / truth): nothing was compared with the author's walk space
    return "PASS"

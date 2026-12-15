# Edit-order sensitivity

This supplementary test was chosen **after** observing 17 A and three B preferences on the original 20-case sample. Freeze both the original ordering and the primary results. Reverse the edit descriptions in the model prompt, retaining labels A through Q, every other byte, case order, CPU worker, greedy decoder, weight digest, five-token limit and prompt cache policy. Record every response, including invalid ones.

Compare the exact first edit, the selected letter, and whether the first choice alone resolves the visible failure. Record elapsed time and token use. This tests sensitivity to one reversal. It cannot distinguish a preference for early positions from a preference for particular letters. It does not add trials to the primary study or change any candidate or protected grade.

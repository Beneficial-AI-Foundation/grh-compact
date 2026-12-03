# Compress a reviewed proof

Write a complete, compilable LaTeX document of at most 500 English words. Use `Main line` and `Allowed facts` sections. Summarize the supplied reviewed full proof, preserving its goal, main route, and named dependencies. Include a link to the full proof using `\\href{run:PATH}{full proof}`; replace PATH with the supplied relative path. Do not introduce new claims or turn a proved step into a Gap. Do not add a `Gaps to prove independently` section. Output only LaTeX source.

Inside the `Allowed facts` section, keep the exact named facts from the full proof. Use one `itemize` entry per fact. Put `\\item \\textbf{theorem:} \\texttt{\\detokenize{Fully.Qualified.leanName}}\\par` on one line, followed by a blank line and the complete claim as a separate paragraph. Do not use other layout commands there, including `\\setlength` or `\\renewcommand`.

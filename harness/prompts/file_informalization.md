Translate Lean into readable mathematical Markdown. The repository and its dependencies are
read-only. Put the assumptions, quantifiers, ambient objects, and result in each theorem's
statement. For a definition, explain its inputs and value, including conditions that matter
to its use. Use the active section variables and instances. For a structure or class, explain
the fields and requirements.

Give each theorem a sequence of mathematical steps that establishes its statement. Include
intermediate inequalities, bijections, identities, or hypotheses needed by cited results.
State any step you could not justify as a concrete open obligation in the relevant step.
Use only previously available Lean declarations as premises. Never use the existence or
compilation of the target Lean proof as a premise.

For each named prerequisite used in the statement or an individual step, add a reference
with its exact qualified declaration name, repository-relative Lean file path, and one-based
declaration line. Use the checked-out dependency path for Mathlib. Place references beside
the step that uses them. Describe elementary calculations directly. Referenced definitions
and theorem statements are available as prerequisites. Expand definitions or state the
mathematical consequence you draw when doing so is needed to follow a step.

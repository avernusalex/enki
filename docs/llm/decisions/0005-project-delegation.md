# 0005. Delegate technical decisions to the project coordinator

The owner confirms one product goal and can explicitly delegate technical scope
inside named writable repositories. The project coordinator records the goal,
observable criteria, selected runtime, component access, exact Git revisions
and verifier digest in its local SQLite database. Reference-only components
participate in verification. A plain project chat and a closed or reopened chat
share the same record.

Beads schedules the work. Its goal and task metadata identify a contract stored
in the coordinator's database. The component binding determines the board,
repository and coordinator path. A worker cannot grant wider rights by editing
a card. The local coordinator performs its usual ownership, test and review
checks. A scope proposal includes the actual observation, the criterion at
risk, effort and a smaller alternative. The project coordinator publishes a
proportionate follow-up or sends an answer to the original Orca chat. The
owner decides questions about product behavior or expanded authority.

Each verified worker leaves a private Git candidate commit with a known parent
and a sealed local report. Later tasks on that component use the candidate as
their base. Different components can run independently. The project verifier
runs against a separate checkout of each selected revision and records its
observations before the parent can close. The primary checkouts and indexes
are outside this delivery mechanism.

The runtime records external operation identities before reconciling effects.
A lost reply is resolved against the original board, worker or Orca receipt.
When the outcome cannot be established, the goal records the evidence needed
to recover. The local Unix user, coordinator database and confirmed verifier
are trusted. Project delegation governs the application workflow and cannot
supply an authentication token, a host permission or deployment approval.

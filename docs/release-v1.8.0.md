## Training Task Management & Performance Analytics

Managers can assign scenarios to all active employees or a selected group, set a deadline and pass mark, and follow each training task from publication through completion.

- Search published tasks by title, scenario, publication date or closure status.
- Filter employee progress by account and outcome. Task lists, rosters and attempt history use server-side pagination with 10 results per page.
- Review individual attempts, six skill scores, team averages and the full roster CSV. Managers do not receive private transcripts or audio through these reports.
- Resume or repeat assigned training from My Tasks. Independent practice stays separate.

### How results are counted

The highest completed score per employee determines pass status. Completion uses the full roster. Average score and pass rate include only employees with a completed score. A later lower score stays visible in history.

### Upgrade from v1.7.0

Stop the local service and back up the SQLite database and configuration. Keep the existing environment and knowledge index. Restart the app and hard-refresh the browser. No new dependencies are required.

For local simulation with fictional data only. See [the training guide](https://github.com/Misaka-14739/fraud-coach/blob/v1.8.0/docs/training-tasks.md).

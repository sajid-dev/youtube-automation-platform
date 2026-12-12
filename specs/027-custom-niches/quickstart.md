# Validation: 027

Run at the end with the other features: `scripts/run-tests.sh` (mock providers, no cost).

On the test stack:

1. Niches page: enter a new niche and confirm. It appears as `recommended` with scores, advice and channel names.
2. Enter the same name again: refused, nothing is charged.
3. Approve it with a channel name. The image appears on its page within a minute.
4. Make the image provider refuse (`settings.mock_media.image = refuse`), approve another niche: the approval
   stands, the failure shows, and "Generate image" works after the setting is restored.
5. Without a session, `/api/niches/{id}/image` is refused.

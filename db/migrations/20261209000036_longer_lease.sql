-- migrate:up
-- Nothing renews a video's lease while one stage runs, and 30 pictures can take about 25 minutes: with 20 minutes
-- a second run could start and buy them again. Only the former default is changed.
UPDATE settings SET value = '45' WHERE key = 'lease_minutes' AND value = '20';

-- migrate:down
UPDATE settings SET value = '20' WHERE key = 'lease_minutes' AND value = '45';

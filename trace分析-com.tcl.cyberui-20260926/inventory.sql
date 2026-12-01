SELECT 'thread' AS section, p.upid,p.pid,p.name AS process_name,t.utid,t.tid,t.name AS name,COUNT(s.id) AS count,MIN(s.ts) AS min_ts,MAX(s.ts) AS max_ts,MAX(CASE WHEN s.dur>=0 AND s.dur<60000000000 THEN s.dur ELSE 0 END) AS max_dur
FROM process p JOIN thread t USING(upid) LEFT JOIN thread_track tt USING(utid) LEFT JOIN slice s ON s.track_id=tt.id
WHERE p.name='com.tcl.cyberui' OR p.name='/system/bin/surfaceflinger'
GROUP BY t.utid
UNION ALL
SELECT 'time_bucket',NULL,NULL,NULL,NULL,NULL,CAST(CAST(ts/10000000000 AS INT)*10 AS TEXT),COUNT(*),MIN(ts),MAX(ts),MAX(CASE WHEN dur>=0 AND dur<60000000000 THEN dur ELSE 0 END) FROM sched GROUP BY CAST(ts/10000000000 AS INT)
ORDER BY section,count DESC LIMIT 250;

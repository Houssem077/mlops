-- ============================================================
-- Fill learning_strategy.prediction_history
-- Generated from the pgAdmin export / PostgreSQL dump
-- ============================================================

TRUNCATE TABLE learning_strategy.prediction_history RESTART IDENTITY;

COPY learning_strategy.prediction_history (
    id,
    incident_id,
    model_version,
    predicted_action,
    validated_action,
    confidence,
    decision_status,
    second_action,
    margin,
    source,
    service_name,
    anomaly_type,
    severity,
    cpu_usage_percent,
    memory_usage_percent,
    disk_usage_percent,
    network_in_kb,
    network_out_kb,
    anomaly_duration_sec,
    created_at,
    model_name,
    second_probability,
    explanation
) FROM stdin;
2	99123	4.0.0	CLEAN_DISK	CLEAN_DISK	0.91842	CONFIDENT	RESTART_SERVICE	0.86631	Database	Cache	System	High	99.33	79.62	98.13	3106.98	9122.49	494	2026-06-11 13:03:10	GradientBoosting_v4	0.05211	The model recommends CLEAN_DISK because disk usage is very high at 98.13%, CPU usage is high at 99.33%, and the anomaly duration is long at 494 seconds.
3	99404	4.0.0	SCALE_RESOURCES	SCALE_RESOURCES	0.94387	CONFIDENT	RESTART_SERVICE	0.91263	Cloud	API	System	High	95.84	93.58	42.71	19714.58	6715.27	515	2026-06-11 13:04:20	GradientBoosting_v4	0.03124	The model recommends SCALE_RESOURCES because CPU usage is high at 95.84%, memory usage is high at 93.58%, and the total network traffic is above 20 MB.
4	99402	4.0.0	SCALE_SERVICE	SCALE_SERVICE	0.87654	CONFIDENT	RESTART_SERVICE	0.80521	Firewall	Web	Application	Critical	95.9	31.78	71.38	16189.8	2365.18	282	2026-06-11 13:05:30	GradientBoosting_v4	0.07133	The model recommends SCALE_SERVICE because the incident is critical, CPU usage is high at 95.90%, and the affected service is Web.
5	99907	4.0.0	ALERT_ADMIN	ALERT_ADMIN	0.97261	CONFIDENT	RESTART_SERVICE	0.95418	Database	Storage	Application	Critical	64.05	68.72	42.94	89.5	15557.2	152	2026-06-11 13:06:40	GradientBoosting_v4	0.01843	The model recommends ALERT_ADMIN because the incident is critical and the outbound traffic ratio is very high, which may indicate an abnormal or risky behavior.
6	99841	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.89125	CONFIDENT	CLEAN_DISK	0.82981	Server	API	Database	Critical	92.23	14.12	95.77	17648.86	17859.88	72	2026-06-11 13:07:50	GradientBoosting_v4	0.06144	The model recommends RESTART_SERVICE because the incident is critical, CPU usage is high at 92.23%, disk usage is high at 95.77%, and network traffic is elevated.
7	99592	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.86473	CONFIDENT	SCALE_RESOURCES	0.79185	Firewall	Web	Network	High	91.88	92.12	2.05	10798.97	11074.71	208	2026-06-11 13:09:00	GradientBoosting_v4	0.07288	The model recommends RESTART_SERVICE because CPU usage and memory usage are both high, and the incident affects the Web service with a high severity level.
8	99935	4.0.0	NO_ACTION	NO_ACTION	0.81236	CONFIDENT	RESTART_SERVICE	0.70694	Endpoint	DB	Security	Low	79.41	70.61	34.82	14729.29	6261.13	31	2026-06-11 13:10:10	GradientBoosting_v4	0.10542	The model recommends NO_ACTION because the incident has low severity and no dominant critical resource signal was detected.
9	99220	4.0.0	NO_ACTION	NO_ACTION	0.76895	AMBIGUOUS	RESTART_SERVICE	0.58474	Server	Web	Network	Critical	44.18	23.82	42.35	10150.71	10539.85	50	2026-06-11 13:11:20	GradientBoosting_v4	0.18421	The model recommends NO_ACTION because the anomaly duration is short and the resource usage values are not critical, even though the severity is critical.
10	99305	4.0.0	CLEAN_DISK	CLEAN_DISK	0.92781	CONFIDENT	RESTART_SERVICE	0.88453	Firewall	Web	System	High	61.85	44.72	92.8	12356.63	14677.73	466	2026-06-11 13:12:30	GradientBoosting_v4	0.04328	The model recommends CLEAN_DISK because disk usage is high at 92.80%, network traffic is above 20 MB, and the anomaly duration is long at 466 seconds.
1	99001	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.84049	CONFIDENT	NO_ACTION	0.756423	Server	Storage	Application	Critical	47.25	46.76	82.17	5571.71	11836.43	246	2026-06-11 13:01:23.140816	GradientBoosting_v4	0.084067	The model recommends RESTART_SERVICE because severity is CRITICAL, anomaly type is APPLICATION, disk usage is elevated at 82.17%, network traffic is moderately elevated (17.00 MB). The confidence is 0.8405 with a decision margin of 0.7564.
11	910001	4.0.0	ALERT_ADMIN	ALERT_ADMIN	0.972	CONFIDENT	RESTART_SERVICE	0.954	Database	Storage	Security	Critical	64.05	68.72	42.94	89.5	15557.2	152	2026-09-01 00:57:34.999638	GradientBoosting_v4	0.018	The model recommends ALERT_ADMIN because the incident is critical and the outbound traffic ratio is very high.
12	910002	4.0.0	ALERT_ADMIN	ALERT_ADMIN	0.951	CONFIDENT	NO_ACTION	0.924	Firewall	API	Security	Critical	71.4	62.8	48.1	120	18400	180	2026-09-01 00:58:34.999638	GradientBoosting_v4	0.027	The model recommends ALERT_ADMIN because the incident has critical severity and abnormal outbound traffic.
13	910003	4.0.0	ALERT_ADMIN	ALERT_ADMIN	0.934	CONFIDENT	RESTART_SERVICE	0.893	Endpoint	Web	Security	High	78.2	69.3	51.4	210	16790	95	2026-09-01 00:59:34.999638	GradientBoosting_v4	0.041	The model recommends ALERT_ADMIN because the security anomaly shows a high outbound traffic ratio.
14	910004	4.0.0	ALERT_ADMIN	ALERT_ADMIN	0.918	CONFIDENT	NO_ACTION	0.866	Router	API	Network	Critical	55.6	60.1	39.7	75	13250	210	2026-09-01 01:00:34.999638	GradientBoosting_v4	0.052	The model recommends ALERT_ADMIN because the network behavior is risky with very high outbound traffic.
15	910005	4.0.0	ALERT_ADMIN	ALERT_ADMIN	0.963	CONFIDENT	RESTART_POD	0.942	Cloud	DB	Security	Critical	82.1	74.2	45.3	98	15990	260	2026-09-01 01:01:34.999638	GradientBoosting_v4	0.021	The model recommends ALERT_ADMIN because the incident is critical and may require administrator intervention.
16	910006	4.0.0	CLEAN_DISK	CLEAN_DISK	0.918	CONFIDENT	RESTART_SERVICE	0.866	Database	Cache	System	High	99.33	79.62	98.13	3106.98	9122.49	494	2026-09-01 01:02:34.999638	GradientBoosting_v4	0.052	The model recommends CLEAN_DISK because disk usage is very high and the anomaly duration is long.
17	910007	4.0.0	CLEAN_DISK	CLEAN_DISK	0.928	CONFIDENT	RESTART_SERVICE	0.885	Firewall	Web	System	High	61.85	44.72	92.8	12356.63	14677.73	466	2026-09-01 01:03:34.999638	GradientBoosting_v4	0.043	The model recommends CLEAN_DISK because disk usage is high and the anomaly duration is long.
18	910008	4.0.0	CLEAN_DISK	CLEAN_DISK	0.944	CONFIDENT	NO_ACTION	0.914	Server	Storage	Storage	Critical	70.5	65.4	96.7	4200	5300	380	2026-09-01 01:04:34.999638	GradientBoosting_v4	0.03	The model recommends CLEAN_DISK because disk usage is critical on the storage service.
19	910009	4.0.0	CLEAN_DISK	CLEAN_DISK	0.903	CONFIDENT	RESTART_SERVICE	0.842	Database	DB	Storage	High	58.2	72.4	94.9	2500	4100	330	2026-09-01 01:05:34.999638	GradientBoosting_v4	0.061	The model recommends CLEAN_DISK because the disk usage is above the critical threshold.
20	910010	4.0.0	CLEAN_DISK	CLEAN_DISK	0.889	CONFIDENT	SCALE_RESOURCES	0.815	Server	Storage	System	High	86.3	77.2	91.6	7600	8900	410	2026-09-01 01:06:34.999638	GradientBoosting_v4	0.074	The model recommends CLEAN_DISK because disk usage is high and resource pressure is elevated.
21	910011	4.0.0	NO_ACTION	NO_ACTION	0.812	CONFIDENT	RESTART_SERVICE	0.707	Endpoint	DB	Security	Low	79.41	70.61	34.82	14729.29	6261.13	31	2026-09-01 01:07:34.999638	GradientBoosting_v4	0.105	The model recommends NO_ACTION because the incident has low severity and no dominant critical signal.
22	910012	4.0.0	NO_ACTION	NO_ACTION	0.769	CONFIDENT	RESTART_SERVICE	0.585	Server	Web	Network	Critical	44.18	23.82	42.35	10150.71	10539.85	50	2026-09-01 01:08:34.999638	GradientBoosting_v4	0.184	The model recommends NO_ACTION because the anomaly duration is short and resource usage is not critical.
23	910013	4.0.0	NO_ACTION	NO_ACTION	0.846	CONFIDENT	RESTART_SERVICE	0.775	Cloud	Cache	System	Low	35.2	41.3	28.7	3200	2900	40	2026-09-01 01:09:34.999638	GradientBoosting_v4	0.071	The model recommends NO_ACTION because the severity is low and the resources are stable.
24	910014	4.0.0	NO_ACTION	NO_ACTION	0.831	CONFIDENT	CLEAN_DISK	0.743	Router	API	Network	Medium	48.1	52.4	39.2	6200	5800	65	2026-09-01 01:10:34.999638	GradientBoosting_v4	0.088	The model recommends NO_ACTION because the metrics do not show a critical resource problem.
25	910015	4.0.0	NO_ACTION	NO_ACTION	0.858	CONFIDENT	RESTART_POD	0.794	Endpoint	Web	Application	Low	42.6	38.9	31.5	2400	2100	28	2026-09-01 01:11:34.999638	GradientBoosting_v4	0.064	The model recommends NO_ACTION because the anomaly is short and low severity.
26	910016	4.0.0	RESTART_POD	RESTART_POD	0.936	CONFIDENT	RESTART_SERVICE	0.897	Cloud	API	Application	High	74.2	81.3	45.6	9400	8700	140	2026-09-01 01:12:34.999638	GradientBoosting_v4	0.039	The model recommends RESTART_POD because the application anomaly affects the API service with high severity.
27	910017	4.0.0	RESTART_POD	RESTART_POD	0.947	CONFIDENT	NO_ACTION	0.921	Server	Cache	Application	High	69.7	76.5	40.3	7200	6900	115	2026-09-01 01:13:34.999638	GradientBoosting_v4	0.026	The model recommends RESTART_POD because the application issue is localized and suitable for pod restart.
28	910018	4.0.0	RESTART_POD	RESTART_POD	0.914	CONFIDENT	RESTART_SERVICE	0.856	Cloud	Web	Application	Critical	83.2	79.4	51.1	8800	9300	100	2026-09-01 01:14:34.999638	GradientBoosting_v4	0.058	The model recommends RESTART_POD because the application anomaly is critical but resource usage is not globally saturated.
29	910019	4.0.0	RESTART_POD	RESTART_POD	0.901	CONFIDENT	SCALE_SERVICE	0.834	Server	API	System	High	80.1	73.6	46.9	6900	7400	90	2026-09-01 01:15:34.999638	GradientBoosting_v4	0.067	The model recommends RESTART_POD because the issue appears limited to the running service instance.
30	910020	4.0.0	RESTART_POD	RESTART_POD	0.929	CONFIDENT	RESTART_SERVICE	0.884	Cloud	Cache	Application	High	77.4	82.1	43.5	8100	8600	130	2026-09-01 01:16:34.999638	GradientBoosting_v4	0.045	The model recommends RESTART_POD because the application anomaly can be handled by restarting the affected pod.
31	910021	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.84	CONFIDENT	NO_ACTION	0.756	Server	Storage	Application	Critical	47.25	46.76	82.17	5571.71	11836.43	246	2026-09-01 01:17:34.999638	GradientBoosting_v4	0.084	The model recommends RESTART_SERVICE because severity is critical and disk usage is elevated.
32	910022	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.891	CONFIDENT	CLEAN_DISK	0.83	Server	API	Database	Critical	92.23	14.12	95.77	17648.86	17859.88	72	2026-09-01 01:18:34.999638	GradientBoosting_v4	0.061	The model recommends RESTART_SERVICE because the incident is critical with high CPU and high disk usage.
33	910023	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.865	CONFIDENT	SCALE_RESOURCES	0.792	Firewall	Web	Network	High	91.88	92.12	2.05	10798.97	11074.71	208	2026-09-01 01:19:34.999638	GradientBoosting_v4	0.073	The model recommends RESTART_SERVICE because CPU and memory usage are high.
34	910024	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.877	CONFIDENT	RESTART_POD	0.809	Database	DB	Application	Critical	83.6	71.2	80.4	6600	12800	240	2026-09-01 01:20:34.999638	GradientBoosting_v4	0.068	The model recommends RESTART_SERVICE because the application incident is critical with elevated disk and network usage.
35	910025	4.0.0	RESTART_SERVICE	RESTART_SERVICE	0.902	CONFIDENT	NO_ACTION	0.853	Server	Cache	System	High	88.7	67.4	79.9	5400	9600	220	2026-09-01 01:21:34.999638	GradientBoosting_v4	0.049	The model recommends RESTART_SERVICE because the service shows high CPU usage and persistent anomaly duration.
36	910026	4.0.0	SCALE_RESOURCES	SCALE_RESOURCES	0.944	CONFIDENT	RESTART_SERVICE	0.913	Cloud	API	System	High	95.84	93.58	42.71	19714.58	6715.27	515	2026-09-01 01:22:34.999638	GradientBoosting_v4	0.031	The model recommends SCALE_RESOURCES because CPU and memory usage are both high.
37	910027	4.0.0	SCALE_RESOURCES	SCALE_RESOURCES	0.932	CONFIDENT	RESTART_SERVICE	0.888	Cloud	Web	System	Critical	96.2	91.4	58.3	18200	7900	490	2026-09-01 01:23:34.999638	GradientBoosting_v4	0.044	The model recommends SCALE_RESOURCES because the service is under high resource pressure.
38	910028	4.0.0	SCALE_RESOURCES	SCALE_RESOURCES	0.919	CONFIDENT	SCALE_SERVICE	0.863	Server	API	System	High	93.7	89.9	64.1	15400	7200	360	2026-09-01 01:24:34.999638	GradientBoosting_v4	0.056	The model recommends SCALE_RESOURCES because CPU and memory usage are above critical thresholds.
39	910029	4.0.0	SCALE_RESOURCES	SCALE_RESOURCES	0.956	CONFIDENT	RESTART_SERVICE	0.934	Cloud	DB	Database	High	97.1	94.2	66.4	13200	11800	530	2026-09-01 01:25:34.999638	GradientBoosting_v4	0.022	The model recommends SCALE_RESOURCES because the database service needs more resources.
40	910030	4.0.0	SCALE_RESOURCES	SCALE_RESOURCES	0.925	CONFIDENT	CLEAN_DISK	0.876	Server	Storage	System	Critical	92.8	90.6	84.2	11100	10400	410	2026-09-01 01:26:34.999638	GradientBoosting_v4	0.049	The model recommends SCALE_RESOURCES because multiple resource metrics are highly elevated.
41	910031	4.0.0	SCALE_SERVICE	SCALE_SERVICE	0.877	CONFIDENT	RESTART_SERVICE	0.806	Firewall	Web	Application	Critical	95.9	31.78	71.38	16189.8	2365.18	282	2026-09-01 01:27:34.999638	GradientBoosting_v4	0.071	The model recommends SCALE_SERVICE because the Web service is critical and CPU usage is high.
42	910032	4.0.0	SCALE_SERVICE	SCALE_SERVICE	0.908	CONFIDENT	SCALE_RESOURCES	0.856	Cloud	API	Application	Critical	89.4	64.2	52.3	17200	3600	300	2026-09-01 01:28:34.999638	GradientBoosting_v4	0.052	The model recommends SCALE_SERVICE because the API service shows high load and critical severity.
43	910033	4.0.0	SCALE_SERVICE	SCALE_SERVICE	0.895	CONFIDENT	RESTART_SERVICE	0.831	Server	Web	Application	High	91.7	58.3	49.2	14300	2900	260	2026-09-01 01:29:34.999638	GradientBoosting_v4	0.064	The model recommends SCALE_SERVICE because the Web service needs more capacity.
44	910034	4.0.0	SCALE_SERVICE	SCALE_SERVICE	0.921	CONFIDENT	RESTART_POD	0.883	Cloud	Web	Network	Critical	86.5	69.8	55.1	19000	4100	340	2026-09-01 01:30:34.999638	GradientBoosting_v4	0.038	The model recommends SCALE_SERVICE because the service has high incoming traffic and critical severity.
45	910035	4.0.0	SCALE_SERVICE	SCALE_SERVICE	0.884	CONFIDENT	SCALE_RESOURCES	0.809	Firewall	API	Application	High	88.9	61.5	47.6	15800	3200	275	2026-09-01 01:31:34.999638	GradientBoosting_v4	0.075	The model recommends SCALE_SERVICE because the affected API service requires scaling.
\.

SELECT setval(
    'learning_strategy.prediction_history_id_seq',
    COALESCE((SELECT MAX(id) FROM learning_strategy.prediction_history), 1),
    true
);

-- Quick validation query:
SELECT COUNT(*) AS prediction_history_count FROM learning_strategy.prediction_history;

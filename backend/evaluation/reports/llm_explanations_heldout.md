# LLM explanation evaluation, set heldout (genuine run)

- Model: `llama3:8b`, Ollama 0.40.21, 2026-12-07T09:38:29+00:00, seed 777
- Inputs: simulated what-if values; decisions from the deterministic rules; nothing stored.
- **Passed all checks: 30/30 (100%)**; others fell back to the template.
- Generation time: median 1.83 s, max 2.86 s.

| Recommendation | Cases | LLM text passed |
|---|---|---|
| Emergency Alert | 6 | 6 |
| Safe Driving | 6 | 6 |
| Slow Down | 6 | 6 |
| Take Rest | 6 | 6 |
| Vehicle Service | 6 | 6 |

Failure reasons (counts): none

Passing the automatic checks does not prove the wording is good or fully faithful; the texts are saved for human review.

## Texts

**1. Emergency Alert** (passed, 1.78 s)

> CARA recommends "Emergency Alert" because the brake health is below 30, indicating a potential safety risk, and the driver reported feeling Angry, which may impair their judgment and reaction time.

**2. Emergency Alert** (passed, 1.89 s)

> CARA recommends "Emergency Alert" because the brake health is critically low at 19.7, which is below the threshold of 30, and the driver reported feeling Angry.

**3. Emergency Alert** (passed, 1.93 s)

> CARA recommends "Emergency Alert" because the engine health is significantly low at 16.9, which is below the threshold of 25, and the driver reported feeling Stressed.

**4. Emergency Alert** (passed, 1.93 s)

> CARA recommends "Emergency Alert" because the brake health is critically low at 13.5, which is below the threshold of 30, and the driver reported feeling Tired.

**5. Emergency Alert** (passed, 1.89 s)

> CARA recommends "Emergency Alert" because the brake health is critically low at 6.9, which is below the threshold of 30, and the driver reported feeling Angry.

**6. Emergency Alert** (passed, 1.97 s)

> CARA recommends "Emergency Alert" because the brake health is below 30, indicating a potential safety risk, and the driver reported feeling Angry, which may impair their judgment and reaction time.

**7. Safe Driving** (passed, 2.21 s)

> CARA recommends "Safe Driving" because no condition matched, indicating that the driving environment and vehicle health are generally safe, with a VHS of 70.2 and an ERS of 6.2.

**8. Safe Driving** (passed, 1.1 s)

> CARA recommends "Safe Driving" because no specific condition matched to trigger a more urgent recommendation.

**9. Safe Driving** (passed, 1.59 s)

> CARA recommends "Safe Driving" because no condition matched, indicating that there are no specific safety concerns or risks that would warrant a more urgent recommendation.

**10. Safe Driving** (passed, 2.12 s)

> CARA recommends "Safe Driving" because no specific condition matched to trigger a more urgent recommendation, and the overall Vehicle Health Score (VHS) is 72.2, indicating a generally healthy vehicle.

**11. Safe Driving** (passed, 2.1 s)

> CARA recommends "Safe Driving" because no specific condition matched to trigger a more urgent recommendation, and the overall Vehicle Health Score (VHS) is 66.3, indicating a relatively healthy vehicle.

**12. Safe Driving** (passed, 1.59 s)

> CARA recommends "Safe Driving" because no condition matched, indicating that there are no specific safety concerns or risks that would warrant a more urgent recommendation.

**13. Slow Down** (passed, 2.05 s)

> CARA recommends "Slow Down" because the Environmental Risk Score (ERS) is 61.4, which is greater than or equal to 60, and the driver reported feeling Stressed.

**14. Slow Down** (passed, 1.21 s)

> CARA recommends "Slow Down" because the driver reported feeling Stressed, which is a priority recommendation.

**15. Slow Down** (passed, 1.19 s)

> CARA recommends "Slow Down" because the driver reported feeling Stressed, which is a priority recommendation.

**16. Slow Down** (passed, 1.19 s)

> CARA recommends "Slow Down" because the driver reported feeling Stressed, which is a priority recommendation.

**17. Slow Down** (passed, 1.21 s)

> CARA recommends "Slow Down" because the driver reported feeling Angry, which is a self-reported mood.

**18. Slow Down** (passed, 1.66 s)

> CARA recommends "Slow Down" because the Environmental Risk Score (ERS) is 64.4, which is greater than or equal to 60.

**19. Take Rest** (passed, 1.74 s)

> CARA recommends "Take Rest" because the driver reported feeling Tired, which is a clear indication that the driver needs to take a break to rest and recharge.

**20. Take Rest** (passed, 1.33 s)

> CARA recommends "Take Rest" because the driver reported feeling Tired, which is the primary reason for this recommendation.

**21. Take Rest** (passed, 1.34 s)

> CARA recommends "Take Rest" because the driver reported feeling Tired, which is the primary reason for this recommendation.

**22. Take Rest** (passed, 1.65 s)

> CARA recommends "Take Rest" because the driver reported feeling Tired, which is a clear indication that the driver needs to take a break to recharge.

**23. Take Rest** (passed, 1.32 s)

> CARA recommends "Take Rest" because the driver reported feeling Tired, which is the primary reason for this recommendation.

**24. Take Rest** (passed, 1.64 s)

> CARA recommends "Take Rest" because the driver reported feeling Tired, which is a clear indication that the driver needs to take a break to recharge.

**25. Vehicle Service** (passed, 2.81 s)

> CARA recommends "Vehicle Service" because the Vehicle Health Score (VHS) is 42.6, which is below the threshold of 60, and the health of the brakes and engine/powertrain are both below 40, indicating potential issues that need to be addressed.

**26. Vehicle Service** (passed, 2.58 s)

> CARA recommends "Vehicle Service" because the Vehicle Health Score (VHS) is 54.9, which is below the threshold of 60, and the brakes health is 37.3, which is also below the threshold of 40.

**27. Vehicle Service** (passed, 2.62 s)

> CARA recommends "Vehicle Service" because the Vehicle Health Score (VHS) is 58.4, which is below the threshold of 60, and the engine/powertrain health is 26.1, which is below the threshold of 40.

**28. Vehicle Service** (passed, 2.82 s)

> CARA recommends "Vehicle Service" because the Vehicle Health Score (VHS) is 40.9, which is below the threshold of 60, and the health of the brakes and engine/powertrain are both below 40, indicating potential issues that need to be addressed.

**29. Vehicle Service** (passed, 2.83 s)

> CARA recommends "Vehicle Service" because the Vehicle Health Score (VHS) is 50.7, which is below the threshold of 60, and the health of the brakes and engine/powertrain are both below 40, indicating potential issues that need to be addressed.

**30. Vehicle Service** (passed, 2.86 s)

> CARA recommends "Vehicle Service" because the Vehicle Health Score (VHS) is 45.7, which is below the threshold of 60, and the health of the brakes and engine/powertrain are both below 40, indicating potential issues that need to be addressed.

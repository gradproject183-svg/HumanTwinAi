/**
 * HumanTwin API client. Types come from `schema.d.ts`, generated from the backend's OpenAPI schema by
 * `npm run generate:api` (scripts/generate_api_client.sh). One source of truth for request and response types.
 */
import createClient from "openapi-fetch";

import type { components, paths } from "./schema";

export type { components, paths };
export type Health = components["schemas"]["HealthOut"];
export type ServiceStatus = components["schemas"]["ServiceStatus"];
export type JobOut = components["schemas"]["JobOut"];
export type ApiErrorBody = components["schemas"]["ErrorBody"];

type S = components["schemas"];
export type Tokens = S["TokensOut"];
export type User = S["UserOut"];
export type Profile = S["ProfileOut"];
export type ProfileIn = S["ProfileIn"];
export type SavedProfile = S["SavedOut"];
export type DeclaredList = S["DeclaredList"];
export type Allergy = S["AllergyOut"];
export type AllergenGroup = S["AllergenGroupOut"];
export type Goal = S["GoalOut"];
export type GoalIn = S["GoalIn"];
export type Lab = S["LabOut"];
export type LabIn = S["LabIn"];
export type Medication = S["MedicationOut"];
export type MedicationIn = S["MedicationIn"];
export type MedicationLookup = S["LookupOut"];
export type ProductOption = S["ProductOption"];
export type Twin = S["TwinOut"];
export type TwinVersion = S["VersionOut"];
export type TwinVersionDetail = S["VersionDetailOut"];
export type TwinChange = S["ChangeOut"];
export type Nutrient = S["NutrientOut"];
export type Totals = S["TotalsOut"];
export type FoodHit = S["FoodHit"];
export type FoodSearch = S["FoodSearchOut"];
export type Food = S["FoodOut"];
export type Portion = S["PortionOut"];
export type MealItemIn = S["MealItemIn"];
export type MealIn = S["MealIn"];
export type MealItem = S["MealItemOut"];
export type Meal = S["MealOut"];
export type MealDetail = S["MealDetailOut"];
export type MealVersion = S["MealVersionOut"];
export type MealSaved = S["MealSavedOut"];
export type MealPreview = S["PreviewOut"];
export type NutritionDay = S["DayOut"];
export type NutritionPeriod = S["PeriodOut"];
export type CatalogueMeal = S["CatalogueMealOut"];
export type PhotoDraft = S["PhotoDraftOut"];
export type PhotoAnalysis = S["AnalysisOut"];
export type Candidate = S["CandidateOut"];
export type FoodOption = S["FoodOption"];
export type AllergenFlag = S["AllergenFlag"];
export type PhotoConfirmIn = S["PhotoConfirmIn"];
export type PhotoItemIn = S["PhotoItemIn"];
export type AnalyzerInfo = S["AnalyzerInfo"];
export type Recommendation = S["RecommendationOut"];
export type RecommendationCheck = S["CheckOut"];
export type RecommendationAsk = S["AskIn"];
export type DailyRecord = S["RecordOut"];
export type DailyRecordDetail = S["RecordDetailOut"];
export type DailyRecordIn = S["RecordsIn"]["records"][number];
export type Exercise = S["ExerciseOut"];
export type Feedback = S["FeedbackOut"];
export type FeedbackIn = S["FeedbackIn"];
export type Progress = S["ProgressOut"];
export type ProgressDay = S["DayProgressOut"];
export type QuickAdd = S["QuickAddOut"];
export type HealthImport = S["ImportIn"];
export type HealthImportResult = S["ImportOut"];
export type SharePermission = S["PermissionOut"];
export type ShareIn = S["ShareIn"];
export type ShareScope = SharePermission["scopes"][number];
export type DietitianName = S["DietitianOut"];
export type Review = S["ReviewOut"];
export type ReviewIn = S["ReviewIn"];
export type ReviewSaved = S["ReviewSavedOut"];
export type ReviewRevision = S["RevisionOut"];
export type PortalSession = S["PortalSessionOut"];
export type Patient = S["PatientOut"];
export type SharedRecords = S["SharedRecordsOut"];
export type SharedProfile = S["SharedProfileOut"];
export type SharedRecommendation = S["SharedRecommendationOut"];
export type CheckableFood = S["CheckableFoodOut"];

export function createApiClient(baseUrl: string, fetchImpl?: typeof fetch) {
  return createClient<paths>({
    baseUrl,
    ...(fetchImpl ? { fetch: fetchImpl } : {}),
  });
}

export type ApiClient = ReturnType<typeof createApiClient>;

/** Random key for the Idempotency-Key header (CI02): reuse the same key when retrying the same request. */
export function newIdempotencyKey(): string {
  const bytes = new Uint8Array(16);
  if (globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let i = 0; i < bytes.length; i++)
      bytes[i] = Math.floor(Math.random() * 256);
  }
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

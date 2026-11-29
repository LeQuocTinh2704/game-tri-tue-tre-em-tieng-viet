export interface AssessmentCompletedPayload {
  [key: string]: unknown;
}

export interface AssessmentSurveyOpenOptions {
  dataKey?: string;
  onLoaded?: () => void;
  onComplete?: (payload: AssessmentCompletedPayload) => void;
  onCloseStart?: () => void;
  onClose?: () => void;
  onRewardTrigger?: (payload: AssessmentCompletedPayload) => void;
}

export class AssessmentSurveyManager {
  public async warmupAssessmentLanguageCache(_dataKey?: string): Promise<void> {}

  public async warmupAssessmentLanguageCaches(_dataKeys?: string[]): Promise<void> {}

  public async open(options: AssessmentSurveyOpenOptions): Promise<void> {
    options.onCloseStart?.();
    options.onClose?.();
  }

  public close(): void {}

  public closeWithTransition(onComplete: () => void): void {
    onComplete?.();
  }
}

const assessmentSurveyManager = new AssessmentSurveyManager();

export default assessmentSurveyManager;

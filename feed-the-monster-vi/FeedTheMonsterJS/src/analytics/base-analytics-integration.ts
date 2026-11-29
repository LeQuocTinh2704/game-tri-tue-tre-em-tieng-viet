export class OfflineAnalyticsService {
  public register(_name: string, _strategy: unknown): void {}
  public track(_eventName: string, _event: object): void {}
}

export class BaseAnalyticsIntegration {
  readonly analyticsService: OfflineAnalyticsService;
  private isInitialized: boolean = false;

  constructor() {
    this.analyticsService = new OfflineAnalyticsService();
  }

  public async initialize(): Promise<void> {
    this.isInitialized = true;
  }

  protected trackCustomEvent(_eventName: string, _event: object): void {}

  protected sessionEnd(): void {}

  get analytics(): OfflineAnalyticsService {
    return this.analyticsService;
  }

  get firebaseApp(): undefined {
    return undefined;
  }

  public isAnalyticsReady(): boolean {
    return this.isInitialized;
  }
}

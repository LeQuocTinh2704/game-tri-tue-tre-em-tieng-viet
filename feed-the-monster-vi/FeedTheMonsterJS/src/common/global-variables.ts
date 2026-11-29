const urlParams = new URLSearchParams(window.location.search);

import { DevelopmentServer, LocalServer, TestServer } from "@constants";
import { Utils } from "@common";

export var pseudoId = urlParams.get("cr_user_id");
export var source = urlParams.get("source") == null ? null : urlParams.get("source");
export var campaign_id = urlParams.get("campaign_id") == null ? null : urlParams.get("campaign_id");
export var container_app_version = urlParams.get("container_app_version");

// export var lang =
  // urlParams.get("cr_lang") == null ? "english" : urlParams.get("cr_lang");

export const lang: string =
  urlParams.get("cr_lang") ?? "vietnamese";

export const font = Utils.getLanguageSpecificFont(lang);
const matchesServerUrl = (serverUrl: string): boolean =>
  Boolean(serverUrl) &&
  serverUrl !== "" &&
  window.location.href.includes(serverUrl);

export const Debugger = {
  LocalLink: matchesServerUrl(LocalServer),
  DevelopmentLink: matchesServerUrl(DevelopmentServer),
  TestLink: matchesServerUrl(TestServer),
  DebugMode: false,
};

export interface Window {
  webkitAudioContext?: typeof AudioContext;
}

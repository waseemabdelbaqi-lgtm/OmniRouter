// Railway Infrastructure as Code for OmniRouter: one always-on service built from ./Dockerfile.
// Apply with `railway config plan` then `railway config apply`; deploy code with `railway up`. See docs/deployment.md.
// No secret values here: the keys below are set as sealed Railway variables and left alone by this file.
import { defineRailway, project, service } from "railway/iac";

export default defineRailway(() => {
  const omnirouter = service("omnirouter", {
    build: { builder: "DOCKERFILE", dockerfilePath: "Dockerfile" },
    healthcheck: "/",
    replicas: 1,
    env: {
      PORT: "8080",
      OMNI_MAX_TOKENS: "10000000", // per-user lifetime token limit; adjust to taste
      RAILWAY_DEPLOYMENT_DRAINING_SECONDS: "900", // let in-flight Claude Code streams finish on redeploys (default 0)
    },
  });

  return project("omnirouter", {
    variables: {
      ignore: [
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "GEMINI_API_KEY",
        "TOGETHER_API_KEY",
        "STABILITY_API_KEY",
        "FIREBASE_CREDENTIALS_JSON",
      ],
    },
    resources: [omnirouter],
  });
});

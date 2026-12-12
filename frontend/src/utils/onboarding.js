const KEYS = {
  started: 'docusense-onboarding-started',
  dismissed: 'docusense-onboarding-dismissed',
  completed: 'docusense-onboarding-completed',
  firstChatMessageSent: 'docusense-first-chat-message-sent',
};

const memory = new Map();

function scopedKey(flag, accountId) {
  return `${KEYS[flag]}:${accountId || 'unknown-account'}`;
}

export function readOnboardingState(accountId) {
  try {
    return Object.fromEntries(
      Object.keys(KEYS).map((key) => [
        key,
        window.localStorage.getItem(scopedKey(key, accountId)) === 'true',
      ]),
    );
  } catch {
    return Object.fromEntries(Object.keys(KEYS).map((key) => [key, memory.get(scopedKey(key, accountId)) === true]));
  }
}

export function setOnboardingFlag(flag, accountId) {
  if (!KEYS[flag]) return;
  memory.set(scopedKey(flag, accountId), true);
  try {
    window.localStorage.setItem(scopedKey(flag, accountId), 'true');
  } catch {
    // Keep the flag available for this page session when storage is disabled.
  }
}

export function markFirstChatMessageSent(accountId) {
  setOnboardingFlag('firstChatMessageSent', accountId);
}

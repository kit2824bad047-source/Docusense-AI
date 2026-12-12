export const SAMPLE_DOCUMENT_NAME = 'docusense-sample-policy.txt';

export const SAMPLE_QUESTIONS = [
  'What are the team’s core collaboration hours?',
  'How much notice should someone give before working remotely?',
  'What does the policy say about equipment reimbursements?',
];

export async function fetchSampleDocument() {
  const response = await fetch('/sample-company-policy.txt');
  if (!response.ok) throw new Error('The sample document could not be downloaded. Please try again.');
  const content = await response.blob();
  return new File([content], SAMPLE_DOCUMENT_NAME, { type: 'text/plain' });
}

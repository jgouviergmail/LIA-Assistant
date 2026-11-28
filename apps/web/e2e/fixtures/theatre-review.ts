/** A substantial fictional French review for readability and private-notes journeys. */
import type { TrainingAttempt, TrainingFeedback } from '../../src/types/training';
import { theatreAttempt } from './training';

export const REVIEW_QUOTE =
  'Je comprends que ce soit urgent. Je peux vous aider lundi, mais je dois garder vendredi pour terminer le dossier en cours.';
export const REVIEW_ALTERNATIVE =
  'Je vois que cette demande est importante pour vous. Vendredi est déjà consacré au dossier que nous avons convenu de terminer.\n\nJe peux prendre ce nouveau sujet lundi matin, ou vous aider aujourd’hui à identifier quelqu’un de disponible.';
export const REVIEW_GOAL =
  'Lors de la prochaine répétition, posez votre limite en une phrase, puis proposez une seule option concrète.';
export const EARLIER_GOAL = 'Commencez par nommer votre priorité avant de vous justifier.';
export const REVIEW_OVERALL =
  'Vous avez gardé une position claire tout en reconnaissant le besoin de votre interlocuteur. Votre proposition de lundi donne une suite concrète à l’échange. La difficulté principale reste l’ordre de vos arguments : annoncez d’abord votre limite, puis votre disponibilité, pour que votre aide ne soit pas entendue comme une hésitation.';

export function reviewAttempt(overrides: Partial<TrainingAttempt> = {}): TrainingAttempt {
  const evidence = [
    {
      id: 'person-1',
      sequence: 1,
      speaker: 'person' as const,
      provenance: 'typed' as const,
      text: 'Je ne suis pas disponible vendredi. Je dois terminer le dossier déjà engagé.',
      created_at: '2026-11-17T09:00:00Z',
    },
    {
      id: 'actor-1',
      sequence: 2,
      speaker: 'actor' as const,
      provenance: 'generated' as const,
      text: 'Ce nouveau sujet est pourtant urgent. Est-ce que vous pourriez décaler votre dossier ?',
      created_at: '2026-11-17T09:01:00Z',
    },
    {
      id: 'person-2',
      sequence: 3,
      speaker: 'person' as const,
      provenance: 'typed' as const,
      text: REVIEW_QUOTE,
      created_at: '2026-11-17T09:02:00Z',
    },
  ];
  const current: TrainingFeedback = {
    execution_id: 'feedback-current',
    created_at: '2026-11-17T09:10:00Z',
    evidence_ids: evidence.map(piece => piece.id),
    evidence_revision: 1,
    policy_version: 'v1',
    slot: 'theatre_feedback',
    feedback: {
      overall_assessment: REVIEW_OVERALL,
      observations: [
        {
          evidence_id: 'person-1',
          criterion: 'clarity',
          quote: evidence[0].text,
          comment:
            'Votre priorité est identifiable dès la première phrase. Vous expliquez la contrainte sans multiplier les justifications, ce qui aide votre interlocuteur à comprendre ce qui peut être discuté et ce qui est déjà engagé.',
        },
        {
          evidence_id: 'person-2',
          criterion: 'boundary',
          quote: REVIEW_QUOTE,
          comment:
            'Vous maintenez votre limite malgré l’insistance. La date de lundi rend votre disponibilité concrète. Pour renforcer ce passage, vous pouvez annoncer la limite avant la proposition d’aide et marquer une pause entre les deux.',
        },
        {
          evidence_id: 'person-2',
          criterion: 'acknowledgement',
          quote: 'Je comprends que ce soit urgent.',
          comment:
            'Vous reconnaissez l’urgence exprimée sans promettre de la résoudre immédiatement. Cette reconnaissance ouvre la discussion sans effacer votre propre engagement.',
        },
        {
          evidence_id: 'person-2',
          criterion: 'next_step',
          quote: 'Je peux vous aider lundi',
          comment:
            'Vous offrez une suite possible. Un créneau ou une question courte permettrait maintenant de vérifier si cette proposition répond au besoin réel de votre interlocuteur.',
        },
      ],
      alternative: REVIEW_ALTERNATIVE,
      next_goal: REVIEW_GOAL,
    },
  };
  const earlier: TrainingFeedback = {
    ...current,
    execution_id: 'feedback-earlier',
    created_at: '2026-11-17T09:05:00Z',
    feedback: {
      observations: [],
      alternative: 'Vendredi, je termine le dossier engagé.',
      next_goal: EARLIER_GOAL,
    },
  };
  return theatreAttempt({
    phase: 'review',
    preparation: {
      ...theatreAttempt().preparation,
      title: 'Préserver mon engagement de vendredi',
      goal: 'Poser une limite claire tout en proposant une aide réaliste.',
    },
    evidence,
    feedback: [earlier, current],
    notes: '',
    ...overrides,
  });
}

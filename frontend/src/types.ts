export interface TeamInfo {
  code: string;
  name: string;
  color: string;
}

export interface User {
  id: string;
  email: string;
  name: string;
  role: "fan" | "admin";
  createdAt?: string;
}

export interface ScoreAfter {
  runs: number;
  wickets: number;
  legalBalls: number;
  overs: string;
  runRate: number;
}

export interface BallEvent {
  type?: string;
  matchId: string;
  cycle: number;
  seq: number;
  innings: number;
  over: number;
  ballInOver: number;
  displayOver: string;
  isLegal: boolean;
  runsBat: number;
  runsExtras: number;
  runsTotal: number;
  extraType: "wide" | "noball" | "bye" | "legbye" | null;
  isWicket: boolean;
  wicketType: string | null;
  dismissedBatter: string | null;
  batter: string;
  nonStriker: string;
  bowler: string;
  battingTeam: string;
  bowlingTeam: string;
  shortLabel: string;
  scoreAfter: ScoreAfter;
  commentary: string | null;
  aiSource: string | null;
  createdAt: string;
  scorecard?: Scorecard;
  predictionWindow?: PredictionWindow;
}

export interface BatterStat {
  name: string;
  runs: number;
  balls: number;
  fours: number;
  sixes: number;
  strikeRate: number;
  out: boolean;
  dismissal: string;
}

export interface BowlerStat {
  name: string;
  legalBalls: number;
  overs: string;
  runs: number;
  wickets: number;
  wides: number;
  noballs: number;
  economy: number;
}

export interface FallOfWicket {
  wicket: number;
  runs: number;
  overs: string;
  batter: string;
  bowler: string;
  type: string;
}

export interface RecentOver {
  over: number;
  runs: number;
  balls: string[];
  complete: boolean;
}

export interface InningsSummaryBrief {
  innings: number;
  battingTeam: TeamInfo;
  runs: number;
  wickets: number;
  overs: string;
  runRate: number;
  isComplete: boolean;
}

export interface InningsDetail extends InningsSummaryBrief {
  bowlingTeam: TeamInfo;
  legalBalls: number;
  extras: {
    wide: number;
    noball: number;
    bye: number;
    legbye: number;
    total: number;
  };
  fours: number;
  sixes: number;
  striker: string;
  nonStriker: string;
  currentBowler: string;
  currentOver: number;
  battingStats: BatterStat[];
  bowlingStats: BowlerStat[];
  overRuns: Record<string, number>;
  fallOfWickets: FallOfWicket[];
  recentOvers: RecentOver[];
}

export interface AIInningsSummary {
  matchId: string;
  cycle: number;
  innings: number;
  team: TeamInfo;
  runs: number;
  wickets: number;
  overs: string;
  runRate: number;
  headline: string;
  highlights: string[];
  provider: string;
  createdAt: string;
}

export interface Scorecard {
  cycle: number;
  lastSeq: number;
  currentInnings: number;
  totalOvers: number;
  battingTeam: TeamInfo;
  bowlingTeam: TeamInfo;
  runs: number;
  wickets: number;
  legalBalls: number;
  overs: string;
  runRate: number;
  extras: {
    wide: number;
    noball: number;
    bye: number;
    legbye: number;
    total: number;
  };
  fours: number;
  sixes: number;
  target: number | null;
  requiredRuns: number | null;
  ballsRemaining: number | null;
  requiredRunRate: number | null;
  striker: string;
  nonStriker: string;
  currentBowler: string;
  partnership: { runs: number; balls: number };
  battingStats: BatterStat[];
  bowlingStats: BowlerStat[];
  fallOfWickets: FallOfWicket[];
  recentOvers: RecentOver[];
  overRuns: Record<string, number>;
  innings: InningsSummaryBrief[];
  inningsDetails: Record<string, InningsDetail>;
  isMatchComplete: boolean;
  resultText: string | null;
  inningsSummaries: AIInningsSummary[];
}

export interface PredictionWindow {
  cycle: number;
  innings: number;
  over: number;
  isOpen: boolean;
  buckets: ("0-5" | "6-10" | "11+")[];
  scoring: { exact: number; adjacent: number; miss: number };
  lockedOvers: { innings: number; over: number }[];
}

export interface MatchItem {
  id: string;
  title: string;
  shortTitle: string;
  format: string;
  venue: string;
  totalOvers: number;
  status: string;
  teamA: TeamInfo;
  teamB: TeamInfo;
  scorecard: Scorecard;
  predictionWindow: PredictionWindow;
}

export interface Prediction {
  id: string;
  matchId: string;
  cycle: number;
  userId: string;
  userName: string;
  innings: number;
  over: number;
  bucket: "0-5" | "6-10" | "11+";
  scored: boolean;
  actualRuns: number | null;
  actualBucket: string | null;
  points: number;
  createdAt: string;
}

export interface LeaderboardEntry {
  rank: number;
  userId: string;
  name: string;
  points: number;
  exactHits: number;
  nearHits: number;
  totalPredictions: number;
  scoredPredictions: number;
}

export interface ChatMessage {
  id: string;
  matchId: string;
  userId: string;
  userName: string;
  role: "fan" | "admin";
  text: string;
  createdAt: string;
}

export interface AskResponse {
  answer: string;
  grounded: boolean;
  refused?: boolean;
  sources?: string[];
  provider?: string;
}

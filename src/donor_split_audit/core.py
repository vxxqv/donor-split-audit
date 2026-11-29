"""Compare exported identities across the partitions of each declared fold."""

from collections import Counter, defaultdict
from dataclasses import dataclass, field

SCHEMA_VERSION = 1
CROSSWALK_SCHEMA_VERSION = 2
COLUMNS = ("fold", "role", "study", "donor", "sample", "section", "cell", "label")
ROLES = ("train", "validation", "test")
LEVELS = ("donor", "sample", "section", "cell")
LINKED_DONOR = "linked_donor"
LEVELS_WITH_CROSSWALK = (*LEVELS, LINKED_DONOR)
CELL_SCOPES = ("study", "sample", "section")
IDENTITY_FIELDS = {"donor": ("donor",), "sample": ("sample",), "section": ("sample", "section")}
CELL_FIELDS = {"study": ("cell",), "sample": ("sample", "cell"), "section": ("sample", "section", "cell")}


class AuditError(ValueError):
    """Input or policy fails the documented contract."""


@dataclass(frozen=True, slots=True)
class Policy:
    required_levels: tuple[str, ...] = ("donor",)
    cell_scope: str = "sample"

    def __post_init__(self):
        if not self.required_levels or any(level not in LEVELS_WITH_CROSSWALK for level in self.required_levels):
            raise AuditError("required levels must be selected from donor, linked_donor, sample, section, and cell")
        if len(set(self.required_levels)) != len(self.required_levels):
            raise AuditError("required levels must be unique")
        if self.cell_scope not in CELL_SCOPES:
            raise AuditError("cell scope must be study, sample, or section")


@dataclass(frozen=True, slots=True)
class SplitRow:
    line: int
    fold: str
    role: str
    study: str
    donor: str
    sample: str
    section: str
    cell: str
    label: str

    def identities(self, cell_scope, donor_crosswalk=None):
        study = (self.study,)
        donor = (*study, self.donor) if self.donor else None
        sample = (*study, self.sample) if self.sample else None
        section = (*sample, self.section) if sample and self.section else None
        parent = {"study": study, "sample": sample, "section": section}[cell_scope]
        cell = (*parent, self.cell) if parent and self.cell else None
        identities = (donor, sample, section, cell)
        if donor_crosswalk is None:
            return identities
        linked = donor_crosswalk.get(donor) if donor is not None else None
        return (*identities, (linked,) if linked is not None else None)


def active_levels(policy, donor_crosswalk):
    if donor_crosswalk is not None:
        return LEVELS_WITH_CROSSWALK
    if LINKED_DONOR in policy.required_levels:
        raise AuditError("linked_donor requires a donor crosswalk")
    return LEVELS


@dataclass(slots=True)
class Observation:
    first_line: int
    rows: int = 1

    def witness(self, role):
        return {"role": role, "first_line": self.first_line, "rows": self.rows}


@dataclass(slots=True)
class Fold:
    rows: Counter = field(default_factory=Counter)
    unresolved: dict = field(default_factory=lambda: defaultdict(Counter))
    groups: dict = field(default_factory=lambda: defaultdict(dict))
    labels: dict = field(default_factory=lambda: defaultdict(Counter))

    def add(self, row, policy, level_names, donor_crosswalk):
        self.rows[row.role] += 1
        self.labels[row.role][row.label] += 1
        for level, identity in zip(level_names, row.identities(policy.cell_scope, donor_crosswalk), strict=True):
            if identity is None:
                self.unresolved[level][row.role] += 1
                continue
            by_role = self.groups[level].setdefault(identity, {})
            observation = by_role.get(row.role)
            if observation is None:
                by_role[row.role] = Observation(row.line)
            else:
                observation.rows += 1

    def summarize_level(self, level, counts_only):
        distinct = Counter()
        repeated = Counter()
        repeated_rows = Counter()
        crossing_count = 0
        crossings = []
        groups = self.groups[level]
        identities = groups if counts_only else sorted(groups)
        for identity in identities:
            by_role = groups[identity]
            for role, observation in by_role.items():
                distinct[role] += 1
                if observation.rows > 1:
                    repeated[role] += 1
                    repeated_rows[role] += observation.rows - 1
            if len(by_role) > 1:
                crossing_count += 1
                if not counts_only:
                    crossings.append({
                        "key": list(identity),
                        "witnesses": [by_role[role].witness(role) for role in ROLES if role in by_role],
                    })
        unresolved = self.unresolved[level]
        status = "crossing_found" if crossing_count else (
            "incomplete" if unresolved else "no_crossing_observed"
        )
        result = {
            "status": status,
            "crossing_keys": crossing_count,
            "partitions": {
                role: {
                    "resolved_rows": self.rows[role] - unresolved[role],
                    "unresolved_rows": unresolved[role],
                    "distinct_keys": distinct[role],
                    "repeated_keys": repeated[role],
                    "additional_rows_for_repeated_keys": repeated_rows[role],
                }
                for role in ROLES if self.rows[role]
            },
        }
        if not counts_only:
            result["crossings"] = crossings
        return result

    def summarize(self, policy, counts_only, level_names):
        levels = {level: self.summarize_level(level, counts_only) for level in level_names}
        if LINKED_DONOR in levels:
            raw = levels["donor"]["partitions"]
            for role, linked in levels[LINKED_DONOR]["partitions"].items():
                linked["missing_donor_rows"] = raw[role]["unresolved_rows"]
                linked["unmapped_donor_rows"] = raw[role]["resolved_rows"] - linked["resolved_rows"]
        expected = [levels[level]["status"] for level in policy.required_levels]
        status = "blocked" if "crossing_found" in expected else (
            "incomplete" if "incomplete" in expected else "eligible"
        )
        partitions = {}
        for role in ROLES:
            if not self.rows[role]:
                continue
            labels = self.labels[role]
            partitions[role] = {"rows": self.rows[role], "unlabelled_rows": labels[""]}
            if not counts_only:
                partitions[role]["label_row_counts"] = dict(sorted(
                    (label, count) for label, count in labels.items() if label
                ))
        return {"status": status, "partitions": partitions, "levels": levels}


def audit(rows, policy, *, counts_only=False, donor_crosswalk=None):
    """Return fold evidence in lexical order, with train and test required in every fold."""
    level_names = active_levels(policy, donor_crosswalk)
    folds = {}
    for row in rows:
        if row.fold not in folds:
            folds[row.fold] = Fold()
        folds[row.fold].add(row, policy, level_names, donor_crosswalk)
    if not folds:
        raise AuditError("the export contains no split assignments")
    reports = {}
    for index, (fold, state) in enumerate(sorted(folds.items()), start=1):
        require_train_and_test(fold, state.rows)
        display_name = f"fold-{index}" if counts_only else fold
        reports[display_name] = state.summarize(policy, counts_only, level_names)
    statuses = [report["status"] for report in reports.values()]
    return {
        "format_version": CROSSWALK_SCHEMA_VERSION if donor_crosswalk is not None else SCHEMA_VERSION,
        "mode": "counts_only" if counts_only else "detailed",
        "status": "blocked" if "blocked" in statuses else (
            "incomplete" if "incomplete" in statuses else "eligible"
        ),
        "policy": {
            "required_levels": list(policy.required_levels),
            "cell_scope": policy.cell_scope,
            "comparisons": "all present partition pairs within each fold",
        },
        "folds": reports,
    }


def require_train_and_test(fold, roles):
    if "train" not in roles or "test" not in roles:
        raise AuditError(f"fold {fold!r} requires at least one train row and one test row")


def locate_unresolved(rows, policy, *, from_line, max_rows, donor_crosswalk=None):
    """Find source lines with unresolved required identities without collecting identity values."""
    counts = dict.fromkeys(policy.required_levels, 0)
    level_names = active_levels(policy, donor_crosswalk)
    fields = {**IDENTITY_FIELDS, "cell": CELL_FIELDS[policy.cell_scope]}
    roles = defaultdict(set)
    unresolved_rows = 0
    locations = []
    next_from_line = None
    for row in rows:
        roles[row.fold].add(row.role)
        missing = {}
        for level, identity in zip(level_names, row.identities(policy.cell_scope, donor_crosswalk), strict=True):
            if level in counts and identity is None:
                counts[level] += 1
                if level == LINKED_DONOR:
                    missing[level] = ["donor_crosswalk_entry"] if row.donor else ["donor"]
                else:
                    missing[level] = [field for field in fields[level] if not getattr(row, field)]
        if not missing:
            continue
        unresolved_rows += 1
        if row.line < from_line:
            continue
        if len(locations) < max_rows:
            locations.append({"line": row.line, "missing_fields": missing})
        elif next_from_line is None:
            next_from_line = row.line

    if not roles:
        raise AuditError("the export contains no split assignments")
    for fold, partitions in sorted(roles.items()):
        require_train_and_test(fold, partitions)
    return {
        "kind": "unresolved-assignments",
        "format_version": CROSSWALK_SCHEMA_VERSION if donor_crosswalk is not None else SCHEMA_VERSION,
        "required_levels": list(policy.required_levels),
        "cell_scope": policy.cell_scope,
        "unresolved_rows": unresolved_rows,
        "unresolved_by_level": counts,
        "locations": locations,
        "next_from_line": next_from_line,
    }

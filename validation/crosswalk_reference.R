# Independent set and join check for the controlled synthetic TSV fixtures.
# Usage: Rscript reference.R assignments.tsv crosswalk.tsv output_directory
args <- commandArgs(trailingOnly = TRUE)
if (length(args) != 3L || !dir.exists(args[3L])) {
  stop("Supply assignment TSV, crosswalk TSV, and an existing output directory.")
}
options(warn = 2L)

read_tsv <- function(path) {
  read.delim(
    path, colClasses = "character", na.strings = NULL, quote = "",
    fill = FALSE, comment.char = "", encoding = "UTF-8",
    check.names = FALSE
  )
}

write_tsv <- function(rows, name) {
  write.table(
    do.call(rbind, rows), file.path(args[3L], name), sep = "\t",
    row.names = FALSE, quote = FALSE, na = "", fileEncoding = "UTF-8"
  )
}

assignments <- read_tsv(args[1L])
crosswalk <- read_tsv(args[2L])
if (anyDuplicated(crosswalk[c("study", "donor")])) {
  stop("The reference fixture must have unique study and donor pairs.")
}
assignments$line <- seq_len(nrow(assignments)) + 1L
joined <- merge(
  assignments, crosswalk, by = c("study", "donor"),
  all.x = TRUE, all.y = FALSE
)
joined <- joined[order(joined$line), ]
roles <- c("train", "validation", "test")
required <- c("donor", "linked_donor")

# The controlled fixture does not use the display separator inside IDs.
key <- function(...) {
  columns <- list(...)
  has_separator <- function(x) any(grepl("|", x, fixed = TRUE))
  if (any(vapply(columns, has_separator, logical(1)))) {
    stop("The reference fixture reserves | for displaying compound keys.")
  }
  blank <- lapply(columns, function(x) is.na(x) | x == "")
  unresolved <- Reduce(`|`, blank)
  answer <- do.call(paste, c(columns, sep = "|"))
  answer[unresolved] <- NA_character_
  answer
}

keys <- with(joined, data.frame(
  donor = key(study, donor),
  sample = key(study, sample),
  section = key(study, sample, section),
  cell = key(study, sample, cell),
  linked_donor = canonical_donor,
  stringsAsFactors = FALSE
))

levels <- partitions <- witnesses <- folds <- locations <- list()
for (fold in sort(unique(joined$fold), method = "radix")) {
  selected <- joined$fold == fold
  part <- joined[selected, ]
  level_status <- setNames(character(ncol(keys)), names(keys))
  for (level in names(keys)) {
    ids <- keys[[level]][selected]
    # Convert the observation lists into disjoint partition sets before testing overlap.
    ids_by_role <- split(ids, part$role)
    distinct_by_role <- lapply(ids_by_role, function(x) unique(x[!is.na(x)]))
    across_roles <- table(unlist(distinct_by_role, use.names = FALSE))
    crossing <- sort(as.character(names(across_roles)[across_roles > 1L]),
                     method = "radix")
    level_status[level] <- if (length(crossing)) {
      "crossing_found"
    } else if (anyNA(ids)) {
      "incomplete"
    } else {
      "no_crossing_observed"
    }
    levels[[length(levels) + 1L]] <- data.frame(
      fold, level, status = level_status[level], crossing_keys = length(crossing)
    )
    for (role in intersect(roles, part$role)) {
      here <- part$role == role
      local_ids <- ids[here]
      frequencies <- table(local_ids)
      linked <- identical(level, "linked_donor")
      partitions[[length(partitions) + 1L]] <- data.frame(
        fold, level, role, resolved_rows = sum(!is.na(local_ids)),
        unresolved_rows = sum(is.na(local_ids)),
        distinct_keys = length(frequencies), repeated_keys = sum(frequencies > 1L),
        additional_rows_for_repeated_keys = sum(frequencies - 1L),
        missing_donor_rows = if (linked) sum(part$donor[here] == "") else NA_integer_,
        unmapped_donor_rows = if (linked) {
          sum(is.na(local_ids) & part$donor[here] != "")
        } else {
          NA_integer_
        }
      )
      for (identity in crossing) {
        lines <- part$line[which(here & ids == identity)]
        if (length(lines)) {
          witnesses[[length(witnesses) + 1L]] <- data.frame(
            fold, level, identity, role, first_line = min(lines), rows = length(lines)
          )
        }
      }
    }
  }
  status <- function(selected_levels) {
    chosen <- level_status[selected_levels]
    if (any(chosen == "crossing_found")) return("blocked")
    if (any(chosen == "incomplete")) return("incomplete")
    "eligible"
  }
  folds[[length(folds) + 1L]] <- data.frame(
    fold, status = status(required), legacy_status = status("donor")
  )
}
for (level in required) {
  for (index in which(is.na(keys[[level]]))) {
    missing <- if (joined$donor[index] == "") "donor" else "donor_crosswalk_entry"
    locations[[length(locations) + 1L]] <- data.frame(
      line = joined$line[index], level, missing
    )
  }
}

write_tsv(folds, "folds.tsv")
write_tsv(levels, "levels.tsv")
write_tsv(partitions, "partitions.tsv")
write_tsv(witnesses, "witnesses.tsv")
write_tsv(locations, "locations.tsv")
cat(R.version.string, "\n")

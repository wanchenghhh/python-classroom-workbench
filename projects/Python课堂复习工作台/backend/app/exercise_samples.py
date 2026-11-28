SAMPLES = ([3, 1, 3, 2, 1], [4, 2, 4, 1, 2], [7, 7, 7], [0, -2, 0, 3, -2], [8, 3, 5, 3, 8])
WORD_SAMPLES = (
    ["pear", "apple", "pear", "grape", "apple"],
    ["lime", "fig", "lime", "kiwi", "fig"],
    ["plum", "berry", "plum", "melon", "berry"],
    ["rose", "iris", "rose", "lily", "iris"],
    ["peach", "apricot", "peach", "cherry", "apricot"],
)


def exercise_sample(question):
    return (WORD_SAMPLES if question.review_id is not None else SAMPLES)[question.sample_id]


def expected_output(sample):
    return list(dict.fromkeys(sample))

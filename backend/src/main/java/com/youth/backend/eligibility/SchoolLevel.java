package com.youth.backend.eligibility;

import java.util.List;
import java.util.Optional;
import java.util.stream.Stream;

/** 학력. 낮은 것부터 적어서 순서로 높낮이를 비교한다. 말은 ProfileDto·공고와 같아야 한다 */
enum SchoolLevel {
    BELOW_HIGH("고졸 미만"),
    IN_HIGH("고교 재학"),
    HIGH_EXPECTED("고졸 예정"),
    HIGH("고교 졸업"),
    IN_COLLEGE("대학 재학"),
    COLLEGE_EXPECTED("대졸 예정"),
    COLLEGE("대학 졸업"),
    GRADUATE("석·박사");

    private final String label;

    SchoolLevel(String label) {
        this.label = label;
    }

    static Optional<SchoolLevel> of(String label) {
        return Stream.of(values()).filter(s -> s.label.equals(label)).findFirst();
    }

    /** 공고에 적힌 학력 전부보다 높은가 */
    static boolean isAboveAll(String mine, List<String> allowed) {
        return of(mine).filter(me -> allowed.stream().map(SchoolLevel::of).flatMap(Optional::stream)
                .allMatch(a -> me.ordinal() > a.ordinal())).isPresent();
    }
}

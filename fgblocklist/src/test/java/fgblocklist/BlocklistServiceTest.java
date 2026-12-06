package fgblocklist;

import org.junit.jupiter.api.Test;

import java.util.Arrays;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNull;

class BlocklistServiceTest {
    private static final Set<String> BLOCKED_CARDS = Set.of("3456", "4567", "5678", "6789");

    @Test
    void flagsBlockedCard() {
        assertEquals("card on blocklist", BlocklistService.blocklistReason("3456", BLOCKED_CARDS));
    }

    @Test
    void allowsCardOutsideList() {
        assertNull(BlocklistService.blocklistReason("1234", BLOCKED_CARDS));
    }

    @Test
    void keepsLeadingZerosAndBatchOrder() {
        var reasons = BlocklistService.reasonsFor("100-0123-UK,200-1234-DE,300-0123-GB", Set.of("0123"));
        assertEquals(Arrays.asList("card on blocklist", null, "card on blocklist"), reasons);
    }
}

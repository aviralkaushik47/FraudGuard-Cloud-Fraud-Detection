#include "velocity.hpp"

#include <cassert>
#include <iostream>

int main() {
    //exactly two appearances pass when the limit is two
    assert(check_velocity("100-2222-UK,150-2222-DE", 2) == std::vector<bool>({false, false}));

    //three appearances flag all three transactions and leave the other card clear
    assert(check_velocity("100-2222-UK,90-8888-UK,150-2222-DE,120-2222-FR", 2)
           == std::vector<bool>({true, false, true, true}));

    //only the two valid transactions for this card count toward the limit
    assert(check_velocity("100-2222-UK,abc-2222-UK,120-2222-DE,0-2222-UK", 2)
           == std::vector<bool>({false, false, false, false}));

    //keep leading zeros in card IDs and accept spaces around an entry
    assert(check_velocity("100-0222-UK, 120-0222-DE ,130-2222-UK", 1)
           == std::vector<bool>({true, true, false}));

    //blank entries keep their positions in a batch. An empty batch has zero results
    assert(check_velocity("100-2222-UK,,120-2222-DE,", 1)
           == std::vector<bool>({true, false, true, false}));
    assert(check_velocity("", 2).empty());
    std::cout << "Velocity unit tests passed\n";
}

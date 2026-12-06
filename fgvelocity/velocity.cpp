#include "velocity.hpp"

#include <algorithm>
#include <unordered_map>

namespace {

//allow spaces around an entry, such as after a comma in the batch
std::string_view trim_transaction(std::string_view transaction) {
    constexpr std::string_view whitespace = " \t\r\n\v\f";
    const auto first = transaction.find_first_not_of(whitespace);
    if (first == std::string_view::npos) {
        return {};
    }
    const auto last = transaction.find_last_not_of(whitespace);
    return transaction.substr(first, last - first + 1);
}

bool is_digit(char character) {
    return character >= '0' && character <= '9';
}

bool is_uppercase(char character) {
    return character >= 'A' && character <= 'Z';
}

std::string_view card_id(std::string_view transaction) {
    transaction = trim_transaction(transaction);
    //the card ID is the middle part of amount-card-country
    const auto first_dash = transaction.find('-');
    if (first_dash == std::string_view::npos) {
        return {};
    }

    const auto second_dash = transaction.find('-', first_dash + 1);
    if (second_dash == std::string_view::npos) {
        return {};
    }

    const auto amount = transaction.substr(0, first_dash);
    const auto card = transaction.substr(first_dash + 1, second_dash - first_dash - 1);
    const auto country = transaction.substr(second_dash + 1);
    const bool positive_amount = std::all_of(amount.begin(), amount.end(), is_digit)
        && amount.find_first_not_of('0') != std::string_view::npos;
    const bool valid_card = card.size() == 4 && std::all_of(card.begin(), card.end(), is_digit);
    const bool valid_country = country.size() == 2
        && std::all_of(country.begin(), country.end(), is_uppercase);

    //an empty card ID keeps an invalid entry in its original position
    if (!positive_amount || !valid_card || !valid_country) {
        return {};
    }
    return card;
}

}  //namespace

std::vector<bool> check_velocity(std::string_view items, std::size_t limit) {
    if (trim_transaction(items).empty()) {
        return {};
    }

    std::unordered_map<std::string_view, std::size_t> counts;
    std::vector<std::string_view> cards;
    std::size_t start = 0;

    //count the full batch first. Keep the card IDs in request order for the response
    while (true) {
        const auto comma = items.find(',', start);
        const auto length = comma == std::string_view::npos ? comma : comma - start;
        const auto card = card_id(items.substr(start, length));
        cards.push_back(card);
        if (!card.empty()) {
            ++counts[card];
        }
        if (comma == std::string_view::npos) {
            break;
        }
        start = comma + 1;
    }

    //the final count applies to every transaction for that card, including the first one
    std::vector<bool> flagged;
    flagged.reserve(cards.size());
    for (const auto card : cards) {
        flagged.push_back(!card.empty() && counts.at(card) > limit);
    }
    return flagged;
}

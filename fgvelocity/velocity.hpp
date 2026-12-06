#pragma once

#include <cstddef>
#include <string_view>
#include <vector>

//return one flag per transaction in the same order as the batch
std::vector<bool> check_velocity(std::string_view items, std::size_t limit);

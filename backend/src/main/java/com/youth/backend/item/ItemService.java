package com.youth.backend.item;

import com.youth.backend.common.ApiException;
import com.youth.backend.common.ErrorCode;
import org.springframework.stereotype.Service;

/** 실무자: 공고를 찾고, 없으면 빨간 카드(NOT_FOUND) */
@Service
public class ItemService {
    private final ItemRepository items;
    private final ItemDetailRepository details;

    public ItemService(ItemRepository items, ItemDetailRepository details) {
        this.items = items;
        this.details = details;
    }

    public ItemResponse get(String itemId) {
        Item item = items.findById(itemId).orElseThrow(() -> new ApiException(ErrorCode.NOT_FOUND));
        return ItemResponse.from(item, details.find(item.getSource(), itemId));
    }
}

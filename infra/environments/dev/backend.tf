terraform {
  required_version = ">= 1.7"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 3.110"
    }
  }

  backend "azurerm" {
    resource_group_name  = "AZ-RG-TFSTATE-KONNEXA-DEV"
    storage_account_name = "aztfstknxdev"
    container_name       = "tfstate"
    key                  = "konnexa.tfstate"
  }
}

provider "azurerm" {
  subscription_id = "74e375ce-88a0-48ce-aac2-d804d22eb3f4"
  features {}
}
